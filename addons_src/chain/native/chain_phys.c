/* chain_phys.c - the chain physics of OpenPara's Chain Generator (rigid links, wire collision, position-based dynamics with small substeps).
   Plain C (no Python headers), loaded with ctypes (chain_physics.py).  GPL-3.0 like the rest of OpenPara.
   Build:  python build.py [linux|windows]   (gcc -O3 for Linux; for Windows cl /MT from Visual Studio, else MinGW gcc, else zig cc).  The libraries are not in the repository:
           the Windows build job of GitHub compiles chain_phys.dll before the add-on is zipped.
   Units: mm, s.  z is up, gravity is -z.  A link is the centreline of a stadium in the local xy plane (x along the link) with a wire of radius AR.
   Everything that has a length (margins, pushes, step limits) scales with the wire diameter, so other chains behave like the 4.826 mm one the numbers were tuned on. */
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#if defined(_WIN32)
#define CW_API __declspec(dllexport)          /* a Windows DLL exports only what is marked: exactly the cw_ functions below */
#else
#define CW_API __attribute__((visibility("default")))
#endif
#define CW_VERSION 1
#define KARC 10
#define VN (2 * (KARC + 1))
#define CAP 24000
#define NSTAT 16
#define PI_ 3.14159265358979323846

typedef struct {
    int N;
    double LEN, WID, WIRE, AR, HL, RHO, PITCH, RB, sc, MARGIN;
    double LOOP[VN * 3], INERT[3];
    double *X, *Q, *V, *Om, *Xp, *Qp, *Xi, *invM, *lockPos, *lockQuat, *PV, *PM, *PH, *pd, *kd, *kdPrev;
    uint8_t *kin, *isLock, *kmoved, *blockedLock, *hooked;
    int *kstall, *blkF;
    /* parameters */
    double g, dt, cLin, cAng, mu, maxPush, vmax, lockStep, lockTurn, jointMax, blockDepth, hardDepth, lkDepth, gdir[3];
    int nsub, iters, guard, relaxing;
    /* holds */
    int npin, *pinLink; double *pinEnd, *pinTarget;
    int grabLink; double grabLocal[3], grabTarget[3];
    /* obstacles */
    int nplane; double *planes;                    /* point(3), normal(3) */
    int nbar; double *bars;                        /* a(3), b(3), r */
    int ntri; double *tri, *triN, *triBox; int *triStamp, stamp, *cand, candCap;
    double glo[3], gcell; int gdim[3]; int *cellStart, *cellTri;
    /* contacts */
    int nc; int *ci, *cj; uint8_t *ck; double *cn, *c1, *c2, *cs1, *cs2, *clam;
    /* state of the guard */
    double dSub, dPrev; int blockedNow, sinceRevert, limited; double glide;
    double *snapX[2], *snapQ[2]; int haveSnap;
    double stat[NSTAT];
    double time; int steps;
} World;

/* ------------------------------------------------------------------ small vector helpers */
static inline void qrot(const double *q, const double *v, double *o) {
    double x = q[0], y = q[1], z = q[2], w = q[3], vx = v[0], vy = v[1], vz = v[2];
    double tx = 2 * (y * vz - z * vy), ty = 2 * (z * vx - x * vz), tz = 2 * (x * vy - y * vx);
    o[0] = vx + w * tx + (y * tz - z * ty); o[1] = vy + w * ty + (z * tx - x * tz); o[2] = vz + w * tz + (x * ty - y * tx);
}
static inline void qrot_inv(const double *q, const double *v, double *o) {
    double x = -q[0], y = -q[1], z = -q[2], w = q[3], vx = v[0], vy = v[1], vz = v[2];
    double tx = 2 * (y * vz - z * vy), ty = 2 * (z * vx - x * vz), tz = 2 * (x * vy - y * vx);
    o[0] = vx + w * tx + (y * tz - z * ty); o[1] = vy + w * ty + (z * tx - x * tz); o[2] = vz + w * tz + (x * ty - y * tx);
}
static inline void qnorm(double *q) { double l = 1.0 / sqrt(q[0] * q[0] + q[1] * q[1] + q[2] * q[2] + q[3] * q[3]); q[0] *= l; q[1] *= l; q[2] *= l; q[3] *= l; }
static inline void qpush(double *q, double dx, double dy, double dz) {      /* q += 0.5 * (d, 0) * q, normalised */
    double x = q[0], y = q[1], z = q[2], w = q[3];
    q[0] += 0.5 * (dx * w + dy * z - dz * y); q[1] += 0.5 * (dy * w + dz * x - dx * z);
    q[2] += 0.5 * (dz * w + dx * y - dy * x); q[3] += 0.5 * (-dx * x - dy * y - dz * z); qnorm(q);
}
static inline double len3(double x, double y, double z) { return sqrt(x * x + y * y + z * z); }

static void iinv(World *W, int i, const double *v, double *o) {            /* world inverse inertia times v */
    double t[3];
    if (W->kin[i]) { o[0] = o[1] = o[2] = 0; return; }
    qrot_inv(W->Q + 4 * i, v, t); t[0] *= W->INERT[0]; t[1] *= W->INERT[1]; t[2] *= W->INERT[2]; qrot(W->Q + 4 * i, t, o);
}
static void applyPos(World *W, int i, double px, double py, double pz, double rx, double ry, double rz) {      /* positional impulse p at offset r */
    double t1[3], t2[3];
    if (W->kin[i]) return;
    double m = W->invM[i]; W->X[3 * i] += m * px; W->X[3 * i + 1] += m * py; W->X[3 * i + 2] += m * pz;
    t1[0] = ry * pz - rz * py; t1[1] = rz * px - rx * pz; t1[2] = rx * py - ry * px; iinv(W, i, t1, t2);
    qpush(W->Q + 4 * i, t2[0], t2[1], t2[2]);
}
static double genInv(World *W, int i, double rx, double ry, double rz, double nx, double ny, double nz) {      /* generalised inverse mass for a push along n at offset r */
    double t1[3], t2[3];
    if (W->kin[i]) return 0;
    t1[0] = ry * nz - rz * ny; t1[1] = rz * nx - rx * nz; t1[2] = rx * ny - ry * nx; iinv(W, i, t1, t2);
    return W->invM[i] + t1[0] * t2[0] + t1[1] * t2[1] + t1[2] * t2[2];
}
static void segSeg(const double *p1, const double *q1, const double *p2, const double *q2, double *out) {      /* closest points of two segments; out = c1(3), c2(3), dist */
    double d1x = q1[0] - p1[0], d1y = q1[1] - p1[1], d1z = q1[2] - p1[2], d2x = q2[0] - p2[0], d2y = q2[1] - p2[1], d2z = q2[2] - p2[2];
    double rx = p1[0] - p2[0], ry = p1[1] - p2[1], rz = p1[2] - p2[2];
    double a = d1x * d1x + d1y * d1y + d1z * d1z, e = d2x * d2x + d2y * d2y + d2z * d2z, f = d2x * rx + d2y * ry + d2z * rz;
    double s, t; const double EPS = 1e-12;
    if (a <= EPS && e <= EPS) { s = t = 0; }
    else if (a <= EPS) { s = 0; t = f / e; t = t < 0 ? 0 : t > 1 ? 1 : t; }
    else {
        double c = d1x * rx + d1y * ry + d1z * rz;
        if (e <= EPS) { t = 0; s = -c / a; s = s < 0 ? 0 : s > 1 ? 1 : s; }
        else {
            double b = d1x * d2x + d1y * d2y + d1z * d2z, den = a * e - b * b;
            s = den > EPS ? (b * f - c * e) / den : 0; s = s < 0 ? 0 : s > 1 ? 1 : s; t = (b * s + f) / e;
            if (t < 0) { t = 0; s = -c / a; s = s < 0 ? 0 : s > 1 ? 1 : s; } else if (t > 1) { t = 1; s = (b - c) / a; s = s < 0 ? 0 : s > 1 ? 1 : s; }
        }
    }
    out[0] = p1[0] + d1x * s; out[1] = p1[1] + d1y * s; out[2] = p1[2] + d1z * s;
    out[3] = p2[0] + d2x * t; out[4] = p2[1] + d2y * t; out[5] = p2[2] + d2z * t;
    out[6] = len3(out[0] - out[3], out[1] - out[4], out[2] - out[5]);
}

/* ------------------------------------------------------------------ the world */
CW_API int cw_version(void) { return CW_VERSION; }

static double *dz(size_t n) { return (double *)calloc(n ? n : 1, sizeof(double)); }

CW_API void cw_free(World *W) {
    if (!W) return;
    double *ds[] = {W->X, W->Q, W->V, W->Om, W->Xp, W->Qp, W->Xi, W->invM, W->lockPos, W->lockQuat, W->PV, W->PM, W->PH, W->pd, W->kd, W->kdPrev, W->pinEnd, W->pinTarget,
                    W->planes, W->bars, W->tri, W->triN, W->triBox, W->cn, W->c1, W->c2, W->cs1, W->cs2, W->clam, W->snapX[0], W->snapX[1], W->snapQ[0], W->snapQ[1]};
    for (size_t k = 0; k < sizeof(ds) / sizeof(ds[0]); k++) free(ds[k]);
    void *ps[] = {W->kin, W->isLock, W->kmoved, W->blockedLock, W->hooked, W->kstall, W->blkF, W->pinLink, W->triStamp, W->cellStart, W->cellTri, W->ci, W->cj, W->ck, W->cand};
    for (size_t k = 0; k < sizeof(ps) / sizeof(ps[0]); k++) free(ps[k]);
    free(W);
}

CW_API void cw_defaults(World *W) {
    double s = W->sc;
    W->g = 9810; W->gdir[0] = 0; W->gdir[1] = 0; W->gdir[2] = -1; W->dt = 1.0 / 60; W->nsub = 20; W->iters = 2; W->cLin = 1.5; W->cAng = 3; W->mu = 0.3;
    W->maxPush = 0.3 * s; W->vmax = 4000 * s; W->lockStep = 0.5 * s; W->lockTurn = 0.01; W->jointMax = W->PITCH + 0.3 * s;
    W->blockDepth = 0.7 * s; W->hardDepth = 1.0 * s; W->lkDepth = 1.0 * s; W->guard = 1; W->relaxing = 0;
}

CW_API World *cw_new(int N, double len, double wid, double wire) {
    if (N < 1) return NULL;
    World *W = (World *)calloc(1, sizeof(World));
    W->N = N; W->LEN = len; W->WID = wid; W->WIRE = wire; W->AR = wire / 2; W->HL = (len - wid) / 2; W->RHO = wid / 2;
    W->PITCH = len - wire; W->RB = len / 2 + W->AR; W->sc = wire / 4.826; W->MARGIN = 0.6 * W->sc;
    int n = 0;
    for (int k = 0; k <= KARC; k++) { double f = -PI_ / 2 + PI_ * k / KARC; W->LOOP[3 * n] = W->HL + W->RHO * cos(f); W->LOOP[3 * n + 1] = W->RHO * sin(f); W->LOOP[3 * n + 2] = 0; n++; }
    for (int k = 0; k <= KARC; k++) { double f = PI_ / 2 - PI_ * k / KARC; W->LOOP[3 * n] = -W->HL - W->RHO * cos(f); W->LOOP[3 * n + 1] = W->RHO * sin(f); W->LOOP[3 * n + 2] = 0; n++; }
    {   /* unit mass spread along the wire */
        double sx = 0, sy = 0, AR = W->AR, HL = W->HL, RHO = W->RHO; const int M = 4000; double arc = PI_ * RHO, per = 4 * HL + 2 * arc;
        for (int k = 0; k < M; k++) {
            double s = (k + 0.5) / M * per, x, y;
            if (s < 2 * HL) { x = -HL + s; y = RHO; }
            else if (s < 2 * HL + arc) { double f = PI_ / 2 - (s - 2 * HL) / RHO; x = HL + RHO * cos(f); y = RHO * sin(f); }
            else if (s < 4 * HL + arc) { x = HL - (s - 2 * HL - arc); y = -RHO; }
            else { double f = -PI_ / 2 + (s - 4 * HL - arc) / RHO; x = -HL - RHO * cos(f); y = RHO * sin(f); }
            sx += x * x; sy += y * y;
        }
        double ixx = sy / M + AR * AR / 4, iyy = sx / M + AR * AR / 4, izz = sx / M + sy / M + AR * AR / 2;
        W->INERT[0] = 1 / ixx; W->INERT[1] = 1 / iyy; W->INERT[2] = 1 / izz;
    }
    W->X = dz(3 * N); W->Q = dz(4 * N); W->V = dz(3 * N); W->Om = dz(3 * N); W->Xp = dz(3 * N); W->Qp = dz(4 * N); W->Xi = dz(3 * N); W->invM = dz(N);
    W->lockPos = dz(3 * N); W->lockQuat = dz(4 * N); W->PV = dz((size_t)N * VN * 3); W->PM = dz((size_t)N * VN * 3); W->PH = dz((size_t)N * VN);
    W->pd = dz(N); W->kd = dz(N); W->kdPrev = dz(N);
    W->kin = (uint8_t *)calloc(N, 1); W->isLock = (uint8_t *)calloc(N, 1); W->kmoved = (uint8_t *)calloc(N, 1); W->blockedLock = (uint8_t *)calloc(N, 1); W->hooked = (uint8_t *)calloc(N, 1);
    W->kstall = (int *)calloc(N, sizeof(int)); W->blkF = (int *)calloc(N, sizeof(int));
    W->pinLink = (int *)calloc(N, sizeof(int)); W->pinEnd = dz(N); W->pinTarget = dz(3 * N);
    W->ci = (int *)calloc(CAP, sizeof(int)); W->cj = (int *)calloc(CAP, sizeof(int)); W->ck = (uint8_t *)calloc(CAP, 1);
    W->cn = dz(3 * CAP); W->c1 = dz(3 * CAP); W->c2 = dz(3 * CAP); W->cs1 = dz(3 * CAP); W->cs2 = dz(3 * CAP); W->clam = dz(CAP);
    W->snapX[0] = dz(3 * N); W->snapX[1] = dz(3 * N); W->snapQ[0] = dz(4 * N); W->snapQ[1] = dz(4 * N);
    for (int i = 0; i < N; i++) { W->Q[4 * i + 3] = 1; W->invM[i] = 1; W->lockQuat[4 * i + 3] = 1; }
    W->grabLink = -1; W->sinceRevert = 99;
    cw_defaults(W);
    return W;
}

/* which: 0 X, 1 Q, 2 V, 3 Om, 4 lockPos, 5 lockQuat, 6 stats, 7 PV (world loop vertices), 8 invM */
CW_API double *cw_array(World *W, int which) {
    switch (which) {
    case 0: return W->X; case 1: return W->Q; case 2: return W->V; case 3: return W->Om; case 4: return W->lockPos; case 5: return W->lockQuat;
    case 6: return W->stat; case 7: return W->PV; case 8: return W->invM; default: return NULL;
    }
}
/* which: 0 kin, 1 isLock, 2 hooked, 3 blockedLock */
CW_API uint8_t *cw_flags(World *W, int which) {
    switch (which) { case 0: return W->kin; case 1: return W->isLock; case 2: return W->hooked; case 3: return W->blockedLock; default: return NULL; }
}
CW_API double cw_get(World *W, int id) {
    switch (id) {
    case 0: return W->AR; case 1: return W->HL; case 2: return W->RHO; case 3: return W->PITCH; case 4: return W->RB; case 5: return W->sc; case 6: return W->MARGIN;
    case 7: return W->nc; case 8: return W->dt * W->steps; default: return 0;
    }
}
/* ids: 0 g, 1 dt, 2 nsub, 3 iters, 4 cLin, 5 cAng, 6 mu, 7 maxPush, 8 vmax, 9 lockStep, 10 lockTurn, 11 jointMax, 12 blockDepth, 13 hardDepth, 14 lkDepth, 15 guard */
CW_API void cw_param(World *W, int id, double v) {
    switch (id) {
    case 0: W->g = v; break; case 1: W->dt = v; break; case 2: W->nsub = (int)v; break; case 3: W->iters = (int)v; break; case 4: W->cLin = v; break; case 5: W->cAng = v; break;
    case 6: W->mu = v; break; case 7: W->maxPush = v; break; case 8: W->vmax = v; break; case 9: W->lockStep = v; break; case 10: W->lockTurn = v; break; case 11: W->jointMax = v; break;
    case 12: W->blockDepth = v; break; case 13: W->hardDepth = v; break; case 14: W->lkDepth = v; break; case 15: W->guard = (int)v; break; case 16: W->gdir[0] = v; break; case 17: W->gdir[1] = v; break; case 18: W->gdir[2] = v; break;
    default: break;
    }
}

/* ------------------------------------------------------------------ holds */
CW_API void cw_set_pins(World *W, int n, const int *link, const double *end, const double *target) {
    if (n > W->N) n = W->N;
    W->npin = n;
    for (int k = 0; k < n; k++) { W->pinLink[k] = link[k]; W->pinEnd[k] = end[k]; for (int c = 0; c < 3; c++) W->pinTarget[3 * k + c] = target[3 * k + c]; }
}
CW_API void cw_set_grab(World *W, int link, const double *local, const double *target) {
    W->grabLink = link;
    if (link >= 0) for (int c = 0; c < 3; c++) { W->grabLocal[c] = local[c]; W->grabTarget[c] = target[c]; }
}
CW_API void cw_grab_target(World *W, const double *target) { for (int c = 0; c < 3; c++) W->grabTarget[c] = target[c]; }
/* locked links are kinematic bodies that glide to lockPos/lockQuat; seat = 1 puts them there at once */
CW_API void cw_seat_locks(World *W, int seat) {
    for (int i = 0; i < W->N; i++) {
        W->kin[i] = W->isLock[i];
        if (W->isLock[i]) {
            if (seat) { for (int k = 0; k < 3; k++) W->X[3 * i + k] = W->lockPos[3 * i + k]; for (int k = 0; k < 4; k++) W->Q[4 * i + k] = W->lockQuat[4 * i + k]; }
            for (int k = 0; k < 3; k++) { W->V[3 * i + k] = 0; W->Om[3 * i + k] = 0; }
            W->kstall[i] = 0; W->blkF[i] = 0;
        }
    }
}

/* ------------------------------------------------------------------ obstacles */
CW_API void cw_clear_obstacles(World *W) {
    W->nplane = 0; W->nbar = 0; W->ntri = 0; free(W->planes); free(W->bars); free(W->tri); free(W->triN); free(W->triBox); free(W->triStamp); free(W->cellStart); free(W->cellTri);
    W->planes = W->bars = W->tri = W->triN = W->triBox = NULL; W->triStamp = W->cellStart = W->cellTri = NULL;
}
CW_API void cw_set_planes(World *W, int n, const double *pn) {            /* point(3), unit normal(3) per plane; the free side is where n . (x - point) > 0 */
    free(W->planes); W->planes = dz(6 * n); W->nplane = n;
    for (int k = 0; k < n; k++) {
        for (int c = 0; c < 6; c++) W->planes[6 * k + c] = pn[6 * k + c];
        double l = len3(W->planes[6 * k + 3], W->planes[6 * k + 4], W->planes[6 * k + 5]); if (l > 0) for (int c = 3; c < 6; c++) W->planes[6 * k + c] /= l;
    }
}
CW_API void cw_set_bars(World *W, int n, const double *abr) {             /* a(3), b(3), radius per bar (a capsule) */
    free(W->bars); W->bars = dz(7 * n); W->nbar = n; memcpy(W->bars, abr, sizeof(double) * 7 * n);
}
CW_API void cw_set_mesh(World *W, int nv, const double *V, int nf, const int32_t *F) {      /* the triangles of every body of the input assembly, one list */
    free(W->tri); free(W->triN); free(W->triBox); free(W->triStamp); free(W->cellStart); free(W->cellTri);
    W->tri = W->triN = W->triBox = NULL; W->triStamp = W->cellStart = W->cellTri = NULL; W->ntri = 0;
    if (nf <= 0 || nv <= 0) return;
    W->tri = dz(9 * (size_t)nf); W->triN = dz(3 * (size_t)nf); W->triBox = dz(6 * (size_t)nf); W->triStamp = (int *)calloc(nf, sizeof(int)); W->stamp = 0;
    int m = 0; double lo[3] = {1e300, 1e300, 1e300}, hi[3] = {-1e300, -1e300, -1e300};
    for (int f = 0; f < nf; f++) {
        int a = F[3 * f], b = F[3 * f + 1], c = F[3 * f + 2]; if (a < 0 || b < 0 || c < 0 || a >= nv || b >= nv || c >= nv) continue;
        double *t = W->tri + 9 * m;
        for (int k = 0; k < 3; k++) { t[k] = V[3 * a + k]; t[3 + k] = V[3 * b + k]; t[6 + k] = V[3 * c + k]; }
        double ux = t[3] - t[0], uy = t[4] - t[1], uz = t[5] - t[2], vx = t[6] - t[0], vy = t[7] - t[1], vz = t[8] - t[2];
        double nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx, l = len3(nx, ny, nz);
        if (l < 1e-12) continue;                                   /* a sliver without area: nothing to touch */
        W->triN[3 * m] = nx / l; W->triN[3 * m + 1] = ny / l; W->triN[3 * m + 2] = nz / l;
        for (int k = 0; k < 3; k++) {
            double mn = fmin(t[k], fmin(t[3 + k], t[6 + k])), mx = fmax(t[k], fmax(t[3 + k], t[6 + k]));
            W->triBox[6 * m + k] = mn; W->triBox[6 * m + 3 + k] = mx; if (mn < lo[k]) lo[k] = mn; if (mx > hi[k]) hi[k] = mx;
        }
        m++;
    }
    W->ntri = m; if (!m) return;
    double cell = W->LEN; int d[3];
    for (;;) {
        double tot = 1; for (int k = 0; k < 3; k++) { d[k] = (int)floor((hi[k] - lo[k]) / cell) + 1; tot *= d[k]; }
        if (tot <= 3.0e6) break; cell *= 1.5;
    }
    for (int k = 0; k < 3; k++) { W->glo[k] = lo[k]; W->gdim[k] = d[k]; } W->gcell = cell;
    size_t nc = (size_t)d[0] * d[1] * d[2]; W->cellStart = (int *)calloc(nc + 1, sizeof(int));
    for (int pass = 0; pass < 2; pass++) {
        int *fill = pass ? (int *)calloc(nc, sizeof(int)) : NULL;
        for (int f = 0; f < m; f++) {
            int i0[3], i1[3];
            for (int k = 0; k < 3; k++) { i0[k] = (int)floor((W->triBox[6 * f + k] - lo[k]) / cell); i1[k] = (int)floor((W->triBox[6 * f + 3 + k] - lo[k]) / cell); if (i0[k] < 0) i0[k] = 0; if (i1[k] >= d[k]) i1[k] = d[k] - 1; }
            for (int a = i0[0]; a <= i1[0]; a++) for (int b = i0[1]; b <= i1[1]; b++) for (int c = i0[2]; c <= i1[2]; c++) {
                size_t id = ((size_t)a * d[1] + b) * d[2] + c;
                if (!pass) W->cellStart[id + 1]++; else W->cellTri[W->cellStart[id] + fill[id]++] = f;
            }
        }
        if (!pass) { for (size_t k = 0; k < nc; k++) W->cellStart[k + 1] += W->cellStart[k]; W->cellTri = (int *)calloc(W->cellStart[nc] ? W->cellStart[nc] : 1, sizeof(int)); }
        else free(fill);
    }
}

/* ------------------------------------------------------------------ world vertices and contacts */
static void worldVerts(World *W, int i) {
    double o[3]; size_t base = (size_t)i * VN * 3;
    for (int k = 0; k < VN; k++) {
        qrot(W->Q + 4 * i, W->LOOP + 3 * k, o);
        W->PV[base + 3 * k] = W->X[3 * i] + o[0]; W->PV[base + 3 * k + 1] = W->X[3 * i + 1] + o[1]; W->PV[base + 3 * k + 2] = W->X[3 * i + 2] + o[2];
    }
    for (int k = 0; k < VN; k++) {            /* segment midpoints and half lengths, for the cheap pre-test */
        int k2 = (k + 1) % VN; const double *a = W->PV + base + 3 * k, *b = W->PV + base + 3 * k2;
        W->PM[base + 3 * k] = (a[0] + b[0]) / 2; W->PM[base + 3 * k + 1] = (a[1] + b[1]) / 2; W->PM[base + 3 * k + 2] = (a[2] + b[2]) / 2;
        W->PH[(size_t)i * VN + k] = len3(a[0] - b[0], a[1] - b[1], a[2] - b[2]) / 2;
    }
}
static void addContact(World *W, int i, int j, int kind, double nx, double ny, double nz, const double *c1w, const double *c2w) {
    int n = W->nc; if (n >= CAP) return; W->nc++;
    double lv[3], lv2[3], so[3], t[3];
    W->ci[n] = i; W->cj[n] = j; W->ck[n] = (uint8_t)kind; W->clam[n] = 0;
    W->cn[3 * n] = nx; W->cn[3 * n + 1] = ny; W->cn[3 * n + 2] = nz;
    lv[0] = c1w[0] - W->X[3 * i]; lv[1] = c1w[1] - W->X[3 * i + 1]; lv[2] = c1w[2] - W->X[3 * i + 2]; qrot_inv(W->Q + 4 * i, lv, lv2);
    for (int k = 0; k < 3; k++) W->c1[3 * n + k] = lv2[k];
    t[0] = -nx * W->AR; t[1] = -ny * W->AR; t[2] = -nz * W->AR; qrot_inv(W->Q + 4 * i, t, so);          /* surface point of body i in its own frame (for friction) */
    for (int k = 0; k < 3; k++) W->cs1[3 * n + k] = lv2[k] + so[k];
    if (j >= 0) {
        lv[0] = c2w[0] - W->X[3 * j]; lv[1] = c2w[1] - W->X[3 * j + 1]; lv[2] = c2w[2] - W->X[3 * j + 2]; qrot_inv(W->Q + 4 * j, lv, lv2);
        for (int k = 0; k < 3; k++) W->c2[3 * n + k] = lv2[k];
        t[0] = nx * W->AR; t[1] = ny * W->AR; t[2] = nz * W->AR; qrot_inv(W->Q + 4 * j, t, so);
        for (int k = 0; k < 3; k++) W->cs2[3 * n + k] = lv2[k] + so[k];
    } else for (int k = 0; k < 3; k++) W->c2[3 * n + k] = c2w[k];
}

/* closest point of triangle abc to p (Ericson, Real-Time Collision Detection 5.1.5) */
static void closest_on_tri(const double *p, const double *a, const double *b, const double *c, double *o) {
    double abx = b[0] - a[0], aby = b[1] - a[1], abz = b[2] - a[2], acx = c[0] - a[0], acy = c[1] - a[1], acz = c[2] - a[2];
    double apx = p[0] - a[0], apy = p[1] - a[1], apz = p[2] - a[2];
    double d1 = abx * apx + aby * apy + abz * apz, d2 = acx * apx + acy * apy + acz * apz;
    if (d1 <= 0 && d2 <= 0) { o[0] = a[0]; o[1] = a[1]; o[2] = a[2]; return; }
    double bpx = p[0] - b[0], bpy = p[1] - b[1], bpz = p[2] - b[2], d3 = abx * bpx + aby * bpy + abz * bpz, d4 = acx * bpx + acy * bpy + acz * bpz;
    if (d3 >= 0 && d4 <= d3) { o[0] = b[0]; o[1] = b[1]; o[2] = b[2]; return; }
    double vc = d1 * d4 - d3 * d2;
    if (vc <= 0 && d1 >= 0 && d3 <= 0) { double v = d1 / (d1 - d3); o[0] = a[0] + v * abx; o[1] = a[1] + v * aby; o[2] = a[2] + v * abz; return; }
    double cpx = p[0] - c[0], cpy = p[1] - c[1], cpz = p[2] - c[2], d5 = abx * cpx + aby * cpy + abz * cpz, d6 = acx * cpx + acy * cpy + acz * cpz;
    if (d6 >= 0 && d5 <= d6) { o[0] = c[0]; o[1] = c[1]; o[2] = c[2]; return; }
    double vb = d5 * d2 - d1 * d6;
    if (vb <= 0 && d2 >= 0 && d6 <= 0) { double w = d2 / (d2 - d6); o[0] = a[0] + w * acx; o[1] = a[1] + w * acy; o[2] = a[2] + w * acz; return; }
    double va = d3 * d6 - d5 * d4;
    if (va <= 0 && (d4 - d3) >= 0 && (d5 - d6) >= 0) { double w = (d4 - d3) / ((d4 - d3) + (d5 - d6)); o[0] = b[0] + w * (c[0] - b[0]); o[1] = b[1] + w * (c[1] - b[1]); o[2] = b[2] + w * (c[2] - b[2]); return; }
    double den = 1.0 / (va + vb + vc), v = vb * den, w = vc * den;
    o[0] = a[0] + abx * v + acx * w; o[1] = a[1] + aby * v + acy * w; o[2] = a[2] + abz * v + acz * w;
}
/* the closest points of segment pq and triangle abc: cs on the segment, ct on the triangle; returns the distance (0 when the segment goes through the triangle) */
static double seg_tri(const double *p, const double *q, const double *a, const double *b, const double *c, const double *nt, double *cs, double *ct) {
    double best = 1e300, o[7], t[3];
    for (int k = 0; k < 3; k++) cs[k] = ct[k] = 0;
    double dp = (p[0] - a[0]) * nt[0] + (p[1] - a[1]) * nt[1] + (p[2] - a[2]) * nt[2], dq = (q[0] - a[0]) * nt[0] + (q[1] - a[1]) * nt[1] + (q[2] - a[2]) * nt[2];
    if (dp * dq < 0) {
        double u = dp / (dp - dq), x[3] = {p[0] + u * (q[0] - p[0]), p[1] + u * (q[1] - p[1]), p[2] + u * (q[2] - p[2])};
        closest_on_tri(x, a, b, c, t);
        if (len3(t[0] - x[0], t[1] - x[1], t[2] - x[2]) < 1e-9) { for (int k = 0; k < 3; k++) cs[k] = ct[k] = x[k]; return 0; }
    }
    closest_on_tri(p, a, b, c, t); double d = len3(t[0] - p[0], t[1] - p[1], t[2] - p[2]); if (d < best) { best = d; for (int k = 0; k < 3; k++) { cs[k] = p[k]; ct[k] = t[k]; } }
    closest_on_tri(q, a, b, c, t); d = len3(t[0] - q[0], t[1] - q[1], t[2] - q[2]); if (d < best) { best = d; for (int k = 0; k < 3; k++) { cs[k] = q[k]; ct[k] = t[k]; } }
    const double *e0[3] = {a, b, c}, *e1[3] = {b, c, a};
    for (int k = 0; k < 3; k++) { segSeg(p, q, e0[k], e1[k], o); if (o[6] < best) { best = o[6]; for (int m = 0; m < 3; m++) { cs[m] = o[m]; ct[m] = o[3 + m]; } } }
    return best;
}

static void mesh_contacts(World *W, int i) {
    if (!W->ntri) return;
    double r = W->RB + W->MARGIN, *c = W->X + 3 * i; int i0[3], i1[3];
    for (int k = 0; k < 3; k++) {
        i0[k] = (int)floor((c[k] - r - W->glo[k]) / W->gcell); i1[k] = (int)floor((c[k] + r - W->glo[k]) / W->gcell);
        if (i0[k] < 0) i0[k] = 0; if (i1[k] >= W->gdim[k]) i1[k] = W->gdim[k] - 1; if (i0[k] > i1[k]) return;
    }
    int nc = 0;
    if (W->candCap < W->ntri) { free(W->cand); W->candCap = W->ntri; W->cand = (int *)malloc(sizeof(int) * W->candCap); }
    int *cand = W->cand;
    if (++W->stamp == 0x7fffffff) { memset(W->triStamp, 0, sizeof(int) * W->ntri); W->stamp = 1; }
    for (int a = i0[0]; a <= i1[0]; a++) for (int b = i0[1]; b <= i1[1]; b++) for (int d = i0[2]; d <= i1[2]; d++) {
        size_t id = ((size_t)a * W->gdim[1] + b) * W->gdim[2] + d;
        for (int s = W->cellStart[id]; s < W->cellStart[id + 1]; s++) { int f = W->cellTri[s]; if (W->triStamp[f] != W->stamp) { W->triStamp[f] = W->stamp; cand[nc++] = f; } }
    }
    if (!nc) return;
    size_t bi = (size_t)i * VN * 3; double reach = W->AR + W->MARGIN;
    for (int a = 0; a < VN; a++) {
        int a2 = (a + 1) % VN; const double *p = W->PV + bi + 3 * a, *q = W->PV + bi + 3 * a2;
        double lo[3], hi[3]; for (int k = 0; k < 3; k++) { lo[k] = fmin(p[k], q[k]) - reach; hi[k] = fmax(p[k], q[k]) + reach; }
        int kept = 0; double kd[4], kn[4][3], kc[4][3], kt[4][3];
        for (int s = 0; s < nc; s++) {
            int f = cand[s]; const double *bx = W->triBox + 6 * f;
            if (bx[0] > hi[0] || bx[3] < lo[0] || bx[1] > hi[1] || bx[4] < lo[1] || bx[2] > hi[2] || bx[5] < lo[2]) continue;
            const double *t = W->tri + 9 * f, *nt = W->triN + 3 * f; double cs[3], ct[3];
            double dist = seg_tri(p, q, t, t + 3, t + 6, nt, cs, ct);
            if (dist - W->AR >= W->MARGIN) continue;
            double n[3];
            if (dist > 1e-7) { n[0] = (cs[0] - ct[0]) / dist; n[1] = (cs[1] - ct[1]) / dist; n[2] = (cs[2] - ct[2]) / dist; }
            else { double side = (c[0] - ct[0]) * nt[0] + (c[1] - ct[1]) * nt[1] + (c[2] - ct[2]) * nt[2], sg = side < 0 ? -1 : 1; n[0] = nt[0] * sg; n[1] = nt[1] * sg; n[2] = nt[2] * sg; }
            int same = -1;
            for (int m = 0; m < kept; m++) if (n[0] * kn[m][0] + n[1] * kn[m][1] + n[2] * kn[m][2] > 0.98) { same = m; break; }
            if (same >= 0) { if (dist < kd[same]) { kd[same] = dist; for (int k = 0; k < 3; k++) { kn[same][k] = n[k]; kc[same][k] = cs[k]; kt[same][k] = ct[k]; } } continue; }
            if (kept < 4) { kd[kept] = dist; for (int k = 0; k < 3; k++) { kn[kept][k] = n[k]; kc[kept][k] = cs[k]; kt[kept][k] = ct[k]; } kept++; }
        }
        for (int m = 0; m < kept; m++) addContact(W, i, -1, 1, kn[m][0], kn[m][1], kn[m][2], kc[m], kt[m]);
    }
}

static void detect(World *W) {
    int N = W->N; W->nc = 0; double close = 0;
    for (int i = 0; i < N; i++) worldVerts(W, i);
    double lim = 2 * W->RB + W->MARGIN, AR = W->AR, MARGIN = W->MARGIN, so[7];
    for (int i = 0; i < N; i++) for (int j = i + 1; j < N; j++) {
        if (W->kin[i] && W->kin[j]) continue;
        double dx = W->X[3 * i] - W->X[3 * j], dy = W->X[3 * i + 1] - W->X[3 * j + 1], dz_ = W->X[3 * i + 2] - W->X[3 * j + 2];
        if (dx * dx + dy * dy + dz_ * dz_ > lim * lim) continue; close++;
        size_t bi = (size_t)i * VN * 3, bj = (size_t)j * VN * 3;
        for (int a = 0; a < VN; a++) {
            int a2 = (a + 1) % VN; double mx = W->PM[bi + 3 * a], my = W->PM[bi + 3 * a + 1], mz = W->PM[bi + 3 * a + 2], ha = W->PH[(size_t)i * VN + a] + 2 * AR + MARGIN;
            for (int b = 0; b < VN; b++) {
                double r = ha + W->PH[(size_t)j * VN + b], ex = mx - W->PM[bj + 3 * b], ey = my - W->PM[bj + 3 * b + 1], ez = mz - W->PM[bj + 3 * b + 2];
                if (ex * ex + ey * ey + ez * ez > r * r) continue;
                int b2 = (b + 1) % VN;
                const double *SA = W->PV + bi + 3 * a, *SB = W->PV + bi + 3 * a2, *SC = W->PV + bj + 3 * b, *SD = W->PV + bj + 3 * b2;
                segSeg(SA, SB, SC, SD, so);
                double gap = so[6] - 2 * AR; if (gap >= MARGIN) continue;
                double nx, ny, nz;
                if (so[6] > 1e-7) { nx = (so[0] - so[3]) / so[6]; ny = (so[1] - so[4]) / so[6]; nz = (so[2] - so[5]) / so[6]; }
                else {
                    double ax = SB[0] - SA[0], ay = SB[1] - SA[1], az = SB[2] - SA[2], bx = SD[0] - SC[0], by = SD[1] - SC[1], bz = SD[2] - SC[2];
                    nx = ay * bz - az * by; ny = az * bx - ax * bz; nz = ax * by - ay * bx; double l = len3(nx, ny, nz); if (l == 0) l = 1; nx /= l; ny /= l; nz /= l;
                }
                addContact(W, i, j, 0, nx, ny, nz, so, so + 3);
            }
        }
    }
    for (int i = 0; i < N; i++) {                         /* obstacles */
        if (W->kin[i]) continue; size_t bi = (size_t)i * VN * 3;
        for (int k = 0; k < W->nplane; k++) {
            const double *pl = W->planes + 6 * k;
            for (int a = 0; a < VN; a++) {
                const double *p = W->PV + bi + 3 * a; double d = (p[0] - pl[0]) * pl[3] + (p[1] - pl[1]) * pl[4] + (p[2] - pl[2]) * pl[5];
                if (d - AR < MARGIN) { double foot[3] = {p[0] - d * pl[3], p[1] - d * pl[4], p[2] - d * pl[5]}; addContact(W, i, -1, 1, pl[3], pl[4], pl[5], p, foot); }
            }
        }
        for (int k = 0; k < W->nbar; k++) {
            const double *br = W->bars + 7 * k;
            for (int a = 0; a < VN; a++) {
                int a2 = (a + 1) % VN; segSeg(W->PV + bi + 3 * a, W->PV + bi + 3 * a2, br, br + 3, so);
                double d = so[6]; if (d < 1e-7 || d - br[6] - AR >= MARGIN) continue;
                double n[3] = {(so[0] - so[3]) / d, (so[1] - so[4]) / d, (so[2] - so[5]) / d}, s[3] = {so[3] + n[0] * br[6], so[4] + n[1] * br[6], so[5] + n[2] * br[6]};
                addContact(W, i, -1, 1, n[0], n[1], n[2], so, s);
            }
        }
        mesh_contacts(W, i);
    }
    W->stat[13] = close;
}

/* ------------------------------------------------------------------ solving */
static void solveContacts(World *W) {
    double deep = 0, AR = W->AR, P1[3], P2[3], R1[3], R2[3], Q1[3], Q2[3];
    for (int c = 0; c < W->nc; c++) {
        int i = W->ci[c], j = W->cj[c]; double nx = W->cn[3 * c], ny = W->cn[3 * c + 1], nz = W->cn[3 * c + 2], gap;
        qrot(W->Q + 4 * i, W->c1 + 3 * c, P1); P1[0] += W->X[3 * i]; P1[1] += W->X[3 * i + 1]; P1[2] += W->X[3 * i + 2];
        if (j >= 0) { qrot(W->Q + 4 * j, W->c2 + 3 * c, P2); P2[0] += W->X[3 * j]; P2[1] += W->X[3 * j + 1]; P2[2] += W->X[3 * j + 2]; gap = (P1[0] - P2[0]) * nx + (P1[1] - P2[1]) * ny + (P1[2] - P2[2]) * nz - 2 * AR; }
        else { P2[0] = W->c2[3 * c]; P2[1] = W->c2[3 * c + 1]; P2[2] = W->c2[3 * c + 2]; gap = (P1[0] - P2[0]) * nx + (P1[1] - P2[1]) * ny + (P1[2] - P2[2]) * nz - AR; }
        if (gap >= 0) continue;
        double d = -gap; if (d > deep) deep = d;
        if (d > W->dSub) W->dSub = d;
        if (j == i + 1 && d > W->pd[i]) W->pd[i] = d;
        if (W->kin[i]) { if (d > W->kd[i]) W->kd[i] = d; }
        if (j >= 0 && W->kin[j]) { if (d > W->kd[j]) W->kd[j] = d; }
        R1[0] = P1[0] - nx * AR - W->X[3 * i]; R1[1] = P1[1] - ny * AR - W->X[3 * i + 1]; R1[2] = P1[2] - nz * AR - W->X[3 * i + 2];
        double w1 = genInv(W, i, R1[0], R1[1], R1[2], nx, ny, nz), w2 = 0;
        if (j >= 0) { R2[0] = P2[0] + nx * AR - W->X[3 * j]; R2[1] = P2[1] + ny * AR - W->X[3 * j + 1]; R2[2] = P2[2] + nz * AR - W->X[3 * j + 2]; w2 = genInv(W, j, R2[0], R2[1], R2[2], nx, ny, nz); }
        double ws = w1 + w2; if (ws <= 0) continue;
        double lam = (d > W->maxPush ? W->maxPush : d) / ws; W->clam[c] += lam;
        applyPos(W, i, lam * nx, lam * ny, lam * nz, R1[0], R1[1], R1[2]);
        if (j >= 0) applyPos(W, j, -lam * nx, -lam * ny, -lam * nz, R2[0], R2[1], R2[2]);
        if (W->mu > 0) {                           /* friction: cancel part of the tangential slip of the contact points during this substep */
            qrot(W->Q + 4 * i, W->cs1 + 3 * c, Q1); Q1[0] += W->X[3 * i]; Q1[1] += W->X[3 * i + 1]; Q1[2] += W->X[3 * i + 2];
            qrot(W->Qp + 4 * i, W->cs1 + 3 * c, P1); P1[0] += W->Xp[3 * i]; P1[1] += W->Xp[3 * i + 1]; P1[2] += W->Xp[3 * i + 2];
            double dx = Q1[0] - P1[0], dy = Q1[1] - P1[1], dz_ = Q1[2] - P1[2];
            if (j >= 0) {
                qrot(W->Q + 4 * j, W->cs2 + 3 * c, Q2); Q2[0] += W->X[3 * j]; Q2[1] += W->X[3 * j + 1]; Q2[2] += W->X[3 * j + 2];
                qrot(W->Qp + 4 * j, W->cs2 + 3 * c, P2); P2[0] += W->Xp[3 * j]; P2[1] += W->Xp[3 * j + 1]; P2[2] += W->Xp[3 * j + 2];
                dx -= Q2[0] - P2[0]; dy -= Q2[1] - P2[1]; dz_ -= Q2[2] - P2[2];
            }
            double dn = dx * nx + dy * ny + dz_ * nz; dx -= dn * nx; dy -= dn * ny; dz_ -= dn * nz; double dl = len3(dx, dy, dz_);
            if (dl > 1e-9) {
                double tx = dx / dl, ty = dy / dl, tz = dz_ / dl, mag = fmin(dl, W->mu * d);
                double f1 = genInv(W, i, R1[0], R1[1], R1[2], tx, ty, tz), f2 = j >= 0 ? genInv(W, j, R2[0], R2[1], R2[2], tx, ty, tz) : 0, fs = f1 + f2;
                if (fs > 0) { double l2 = mag / fs; applyPos(W, i, -l2 * tx, -l2 * ty, -l2 * tz, R1[0], R1[1], R1[2]); if (j >= 0) applyPos(W, j, l2 * tx, l2 * ty, l2 * tz, R2[0], R2[1], R2[2]); }
            }
        }
    }
    if (deep > W->stat[3]) W->stat[3] = deep;
}
static void solveJoints(World *W) {          /* two hooked links can never be further apart than a taut joint (wires touching): stops a hard pull from tearing the chain */
    double dm = W->jointMax;
    for (int i = 0; i < W->N - 1; i++) {
        int j = i + 1; double dx = W->X[3 * j] - W->X[3 * i], dy = W->X[3 * j + 1] - W->X[3 * i + 1], dz_ = W->X[3 * j + 2] - W->X[3 * i + 2], d = len3(dx, dy, dz_);
        if (d <= dm) continue;
        double wi = W->kin[i] ? 0 : W->invM[i], wj = W->kin[j] ? 0 : W->invM[j], ws = wi + wj; if (ws <= 0) continue;
        double l = (d - dm) / ws / d;
        W->X[3 * i] += dx * l * wi; W->X[3 * i + 1] += dy * l * wi; W->X[3 * i + 2] += dz_ * l * wi;
        W->X[3 * j] -= dx * l * wj; W->X[3 * j + 1] -= dy * l * wj; W->X[3 * j + 2] -= dz_ * l * wj;
    }
}
static double pointPull(World *W, int i, const double *local, double tx, double ty, double tz, double maxStep) {      /* pull a point of body i towards a target; returns the remaining error */
    double P[3]; qrot(W->Q + 4 * i, local, P); P[0] += W->X[3 * i]; P[1] += W->X[3 * i + 1]; P[2] += W->X[3 * i + 2];
    double ex = tx - P[0], ey = ty - P[1], ez = tz - P[2], d = len3(ex, ey, ez); if (d < 1e-9) return 0;
    double nx = ex / d, ny = ey / d, nz = ez / d, step = maxStep > 0 && d > maxStep ? maxStep : d;
    double rx = P[0] - W->X[3 * i], ry = P[1] - W->X[3 * i + 1], rz = P[2] - W->X[3 * i + 2], w = genInv(W, i, rx, ry, rz, nx, ny, nz); if (w <= 0) return d;
    double lam = step / w; applyPos(W, i, lam * nx, lam * ny, lam * nz, rx, ry, rz); return d;
}
static double applyHolds(World *W) {
    double err = 0, s = W->sc;
    for (int k = 0; k < W->npin; k++) {
        double loc[3] = {W->pinEnd[k] * W->HL, 0, 0};
        double e = pointPull(W, W->pinLink[k], loc, W->pinTarget[3 * k], W->pinTarget[3 * k + 1], W->pinTarget[3 * k + 2], 0.25 * s); if (e > err) err = e;
    }
    if (W->grabLink >= 0) pointPull(W, W->grabLink, W->grabLocal, W->grabTarget[0], W->grabTarget[1], W->grabTarget[2], 0.2 * s);
    return err;
}
static void moveLock(World *W, int i) {            /* a locked link glides to its target pose at a limited speed, so it cannot jump through a neighbour's wire */
    W->kmoved[i] = 0;
    if (W->kstall[i] > 0) { W->kstall[i]--; if (W->glide < 1) W->glide = 1; return; }      /* blocked a moment ago: wait before trying again */
    double tx = W->lockPos[3 * i], ty = W->lockPos[3 * i + 1], tz = W->lockPos[3 * i + 2];
    for (int j = 0; j < W->N; j++) {                /* two locks can never be further apart than the chain between them is long: the target is pulled back onto that limit */
        if (j == i || !W->kin[j]) continue;
        double mx = abs(i - j) * W->PITCH * 0.995, cx = W->X[3 * j], cy = W->X[3 * j + 1], cz = W->X[3 * j + 2];
        double ex = tx - cx, ey = ty - cy, ez = tz - cz, el = len3(ex, ey, ez);
        if (el > mx && el > 1e-9) { double f = mx / el; tx = cx + ex * f; ty = cy + ey * f; tz = cz + ez * f; W->limited = 1; }
    }
    double dx = tx - W->X[3 * i], dy = ty - W->X[3 * i + 1], dz_ = tz - W->X[3 * i + 2], d = len3(dx, dy, dz_);
    W->kmoved[i] = d > 1e-9 ? 1 : 0;
    if (d - W->lockStep > W->glide) W->glide = d - W->lockStep;
    if (d > 1e-9) { double f = d > W->lockStep ? W->lockStep / d : 1; W->X[3 * i] += dx * f; W->X[3 * i + 1] += dy * f; W->X[3 * i + 2] += dz_ * f; }
    double *q = W->Q + 4 * i, *tq = W->lockQuat + 4 * i;
    double dot = q[0] * tq[0] + q[1] * tq[1] + q[2] * tq[2] + q[3] * tq[3], sg = dot < 0 ? -1 : 1; dot = fabs(dot);
    double ang = 2 * acos(dot > 1 ? 1 : dot);
    if ((ang - W->lockTurn) * 20 > W->glide) W->glide = (ang - W->lockTurn) * 20;
    if (ang > 1e-6) W->kmoved[i] = 1;
    if (ang > 1e-6) { double f = ang > W->lockTurn ? W->lockTurn / ang : 1; for (int k = 0; k < 4; k++) q[k] = q[k] * (1 - f) + sg * tq[k] * f; qnorm(q); }
}
static void substep(World *W, double h) {
    int N = W->N; double g = W->g, kl = 1 / (1 + W->cLin * h), ka = 1 / (1 + W->cAng * h), s = W->sc;
    for (int i = 0; i < N; i++) {
        for (int k = 0; k < 3; k++) W->Xp[3 * i + k] = W->X[3 * i + k];
        for (int k = 0; k < 4; k++) W->Qp[4 * i + k] = W->Q[4 * i + k];
        if (W->kin[i]) { if (W->isLock[i]) moveLock(W, i); continue; }
        for (int k = 0; k < 3; k++) W->V[3 * i + k] += W->gdir[k] * g * h;
        for (int k = 0; k < 3; k++) { W->V[3 * i + k] *= kl; W->Om[3 * i + k] *= ka; W->X[3 * i + k] += h * W->V[3 * i + k]; }
        qpush(W->Q + 4 * i, h * W->Om[3 * i], h * W->Om[3 * i + 1], h * W->Om[3 * i + 2]);
    }
    for (int i = 0; i < 3 * N; i++) W->Xi[i] = W->X[i];
    detect(W);
    if (W->guard) { memset(W->kd, 0, sizeof(double) * N); W->dSub = 0; }
    double err = 0;
    for (int it = 0; it < W->iters; it++) { double e = applyHolds(W); if (e > err) err = e; solveContacts(W); solveJoints(W); }
    W->stat[4] = err;
    if (W->guard) for (int i = 0; i < N; i++) if (W->kin[i] && !W->kmoved[i]) W->kdPrev[i] = W->kd[i];      /* at rest: this is the pressure a move has to improve on */
    if (W->guard) for (int i = 0; i < N; i++) if (W->kin[i] && W->kmoved[i]) {      /* a locked link being forced further into a neighbour's wire: undo its move; pressure that was already there (a taut chain) does not stop it moving away */
        double kd = W->kd[i];
        if (kd > W->hardDepth * 2 || (kd > W->hardDepth && kd > W->kdPrev[i] + 0.005 * s) || (kd > W->blockDepth && kd > W->kdPrev[i] + 0.05 * s) ||
            (W->dSub > 1.3 * s && W->dSub > W->dPrev + 0.01 * s) || (W->dSub > 0.8 * s && W->dSub > W->dPrev + 0.1 * s)) {
            for (int k = 0; k < 3; k++) W->X[3 * i + k] = W->Xp[3 * i + k];
            for (int k = 0; k < 4; k++) W->Q[4 * i + k] = W->Qp[4 * i + k];
            W->kstall[i] = 4; W->blockedNow++; W->blockedLock[i] = 1;
        } else W->kdPrev[i] = kd;
    }
    if (W->guard && !W->blockedNow) W->dPrev = W->dSub;
    if (W->guard && W->blockedNow) { int any = 0; for (int i = 0; i < N; i++) if (W->kin[i] && W->kmoved[i]) any = 1; if (!any) W->dPrev = W->dSub; }
    double ms = 0, mo = 0;
    for (int i = 0; i < N; i++) {
        if (W->kin[i]) continue;
        for (int k = 0; k < 3; k++) W->V[3 * i + k] = (W->X[3 * i + k] - W->Xp[3 * i + k]) / h;
        if (W->relaxing) { for (int k = 0; k < 3; k++) { W->V[3 * i + k] = 0; W->Om[3 * i + k] = 0; } continue; }
        { double s0 = len3(W->V[3 * i], W->V[3 * i + 1], W->V[3 * i + 2]); if (s0 > W->vmax) { double f = W->vmax / s0; for (int k = 0; k < 3; k++) W->V[3 * i + k] *= f; } }
        const double *q = W->Q + 4 * i; double qx = q[0], qy = q[1], qz = q[2], qw = q[3], px = -W->Qp[4 * i], py = -W->Qp[4 * i + 1], pz = -W->Qp[4 * i + 2], pw = W->Qp[4 * i + 3];
        double dx = qw * px + qx * pw + qy * pz - qz * py, dy = qw * py - qx * pz + qy * pw + qz * px, dz_ = qw * pz + qx * py - qy * px + qz * pw, dw = qw * pw - qx * px - qy * py - qz * pz;
        double sc = dw < 0 ? -2 / h : 2 / h; W->Om[3 * i] = dx * sc; W->Om[3 * i + 1] = dy * sc; W->Om[3 * i + 2] = dz_ * sc;
        double sp = len3(W->V[3 * i], W->V[3 * i + 1], W->V[3 * i + 2]); if (sp > ms) ms = sp; double so = len3(W->Om[3 * i], W->Om[3 * i + 1], W->Om[3 * i + 2]); if (so > mo) mo = so;
    }
    W->stat[0] = ms; W->stat[1] = mo;
}

/* ------------------------------------------------------------------ hooks: two hooked links are linked (|linking number| = 1); a wire crossing changes it */
CW_API double cw_linking(World *W, int a, int b) {
    worldVerts(W, a); worldVerts(W, b);
    const double *P = W->PV; size_t A = (size_t)a * VN * 3, B = (size_t)b * VN * 3; double tot = 0;
    for (int i = 0; i < VN; i++) {
        int i2 = (i + 1) % VN; const double *p1 = P + A + 3 * i, *p2 = P + A + 3 * i2;
        for (int j = 0; j < VN; j++) {
            int j2 = (j + 1) % VN; const double *p3 = P + B + 3 * j, *p4 = P + B + 3 * j2;
            double r13x = p1[0] - p3[0], r13y = p1[1] - p3[1], r13z = p1[2] - p3[2], r14x = p1[0] - p4[0], r14y = p1[1] - p4[1], r14z = p1[2] - p4[2];
            double r23x = p2[0] - p3[0], r23y = p2[1] - p3[1], r23z = p2[2] - p3[2], r24x = p2[0] - p4[0], r24y = p2[1] - p4[1], r24z = p2[2] - p4[2];
            double n1x = r13y * r14z - r13z * r14y, n1y = r13z * r14x - r13x * r14z, n1z = r13x * r14y - r13y * r14x, l = len3(n1x, n1y, n1z); if (l == 0) l = 1; n1x /= l; n1y /= l; n1z /= l;
            double n2x = r14y * r24z - r14z * r24y, n2y = r14z * r24x - r14x * r24z, n2z = r14x * r24y - r14y * r24x; l = len3(n2x, n2y, n2z); if (l == 0) l = 1; n2x /= l; n2y /= l; n2z /= l;
            double n3x = r24y * r23z - r24z * r23y, n3y = r24z * r23x - r24x * r23z, n3z = r24x * r23y - r24y * r23x; l = len3(n3x, n3y, n3z); if (l == 0) l = 1; n3x /= l; n3y /= l; n3z /= l;
            double n4x = r23y * r13z - r23z * r13y, n4y = r23z * r13x - r23x * r13z, n4z = r23x * r13y - r23y * r13x; l = len3(n4x, n4y, n4z); if (l == 0) l = 1; n4x /= l; n4y /= l; n4z /= l;
#define CL(v) ((v) > 1 ? 1 : (v) < -1 ? -1 : (v))
            double om = asin(CL(n1x * n2x + n1y * n2y + n1z * n2z)) + asin(CL(n2x * n3x + n2y * n3y + n2z * n3z)) + asin(CL(n3x * n4x + n3y * n4y + n3z * n4z)) + asin(CL(n4x * n1x + n4y * n1y + n4z * n1z));
#undef CL
            double e1x = p4[0] - p3[0], e1y = p4[1] - p3[1], e1z = p4[2] - p3[2], e2x = p2[0] - p1[0], e2y = p2[1] - p1[1], e2z = p2[2] - p1[2];
            double sg = (e1y * e2z - e1z * e2y) * r13x + (e1z * e2x - e1x * e2z) * r13y + (e1x * e2y - e1y * e2x) * r13z;
            tot += sg > 0 ? om : sg < 0 ? -om : 0;
        }
    }
    return tot / (4 * PI_);
}
CW_API void cw_mark_hooked(World *W) {          /* remember which neighbouring links are linked now: only those are protected from coming apart */
    memset(W->hooked, 0, W->N);
    for (int i = 0; i < W->N - 1; i++) W->hooked[i] = fabs(cw_linking(W, i, i + 1)) > 0.5 ? 1 : 0;
    W->haveSnap = 0; W->sinceRevert = 99;
}
static void saveSnap(World *W, int k) { memcpy(W->snapX[k], W->X, sizeof(double) * 3 * W->N); memcpy(W->snapQ[k], W->Q, sizeof(double) * 4 * W->N); }
static void restoreSnap(World *W, int k) {          /* back to a frame in which every joint was still linked; whatever pushed it there stops */
    memcpy(W->X, W->snapX[k], sizeof(double) * 3 * W->N); memcpy(W->Q, W->snapQ[k], sizeof(double) * 4 * W->N);
    memset(W->V, 0, sizeof(double) * 3 * W->N); memset(W->Om, 0, sizeof(double) * 3 * W->N);
    for (int i = 0; i < W->N; i++) {
        if (W->isLock[i]) { for (int c = 0; c < 3; c++) W->lockPos[3 * i + c] = W->X[3 * i + c]; for (int c = 0; c < 4; c++) W->lockQuat[4 * i + c] = W->Q[4 * i + c]; }
        if (W->grabLink == i) { double r[3]; qrot(W->Q + 4 * i, W->grabLocal, r); for (int c = 0; c < 3; c++) W->grabTarget[c] = W->X[3 * i + c] + r[c]; }
    }
}

static void stepFrame(World *W) {
    int n = W->nsub; double h = W->dt / n, s = W->sc;
    W->stat[3] = 0; W->glide = 0; W->blockedNow = 0; memset(W->blockedLock, 0, W->N); memset(W->pd, 0, sizeof(double) * W->N);
    if (!W->haveSnap) { saveSnap(W, 0); saveSnap(W, 1); W->haveSnap = 1; }
    for (int k = 0; k < n; k++) substep(W, h);
    W->stat[7] = 0;
    if (W->guard) {
        int bad = 0; W->stat[12] = -1;
        for (int i = 0; i < W->N - 1 && !bad; i++) if (W->hooked[i] && W->pd[i] > W->lkDepth && fabs(cw_linking(W, i, i + 1)) < 0.5) { bad = 1; W->stat[12] = i; }
        if (bad) { restoreSnap(W, W->sinceRevert < 12 ? 0 : 1); W->sinceRevert = 0; W->stat[7] = 1; }      /* the nearest calm frame first; if that falls apart again soon, an even calmer one */
        else { W->sinceRevert++; double pm = 0; for (int i = 0; i < W->N - 1; i++) if (W->pd[i] > pm) pm = W->pd[i]; if (pm < 1.0 * s) saveSnap(W, 1); if (pm < 0.5 * s) saveSnap(W, 0); }
        /* (the snapshots are named as in the prototype: A = calmest, B = calm) */
    }
    double touching = 0; for (int c = 0; c < W->nc; c++) if (W->clam[c] > 0) touching++;
    W->stat[6] = touching; W->stat[5] = W->nc;
    if (W->guard) {      /* a lock that stays blocked is left where it stopped, so its target no longer asks for the impossible */
        W->stat[11] = 0;
        for (int i = 0; i < W->N; i++) {
            W->blkF[i] = W->blockedLock[i] ? W->blkF[i] + 1 : 0;
            if (W->blkF[i] >= 8 && W->isLock[i]) { for (int c = 0; c < 3; c++) W->lockPos[3 * i + c] = W->X[3 * i + c]; for (int c = 0; c < 4; c++) W->lockQuat[4 * i + c] = W->Q[4 * i + c]; W->blkF[i] = 0; W->stat[11] = 1; }
        }
    }
    W->stat[8] = W->blockedNow; W->stat[9] = W->glide; W->stat[10] = W->limited; W->limited = 0; W->time += W->dt; W->steps++;
    double sum = 0; int nf = 0; for (int i = 0; i < W->N; i++) if (!W->kin[i]) { sum += W->V[3 * i] * W->V[3 * i] + W->V[3 * i + 1] * W->V[3 * i + 1] + W->V[3 * i + 2] * W->V[3 * i + 2]; nf++; }
    W->stat[2] = nf ? sqrt(sum / nf) : 0;                  /* RMS speed of the free links, mm/s: how far the chain is from rest */
    W->stat[14] = W->time; W->stat[15] = W->steps;
}

/* the numbers the checks of a result need: out[0] the least distance between the wires of two links in wire diameters (1 = touching), out[1] the deepest a wire is in an obstacle (mm),
   out[2] how far a pin is from its point (mm), out[3] how many joints that were linked are not any more, out[4] the longest distance between neighbouring centres in taut spacings */
CW_API void cw_check(World *W, double *out) {
    detect(W);
    double minGap = W->MARGIN, deep = 0, AR = W->AR, P1[3], P2[3];
    for (int c = 0; c < W->nc; c++) {
        int i = W->ci[c], j = W->cj[c]; double nx = W->cn[3 * c], ny = W->cn[3 * c + 1], nz = W->cn[3 * c + 2], gap;
        qrot(W->Q + 4 * i, W->c1 + 3 * c, P1); P1[0] += W->X[3 * i]; P1[1] += W->X[3 * i + 1]; P1[2] += W->X[3 * i + 2];
        if (j >= 0) { qrot(W->Q + 4 * j, W->c2 + 3 * c, P2); P2[0] += W->X[3 * j]; P2[1] += W->X[3 * j + 1]; P2[2] += W->X[3 * j + 2]; gap = (P1[0] - P2[0]) * nx + (P1[1] - P2[1]) * ny + (P1[2] - P2[2]) * nz - 2 * AR; if (gap < minGap) minGap = gap; }
        else { P2[0] = W->c2[3 * c]; P2[1] = W->c2[3 * c + 1]; P2[2] = W->c2[3 * c + 2]; gap = (P1[0] - P2[0]) * nx + (P1[1] - P2[1]) * ny + (P1[2] - P2[2]) * nz - AR; if (-gap > deep) deep = -gap; }
    }
    out[0] = (2 * AR + minGap) / (2 * AR); out[1] = deep;
    double miss = 0;
    for (int k = 0; k < W->npin; k++) {
        int i = W->pinLink[k]; double loc[3] = {W->pinEnd[k] * W->HL, 0, 0}, P[3]; qrot(W->Q + 4 * i, loc, P);
        double e = len3(P[0] + W->X[3 * i] - W->pinTarget[3 * k], P[1] + W->X[3 * i + 1] - W->pinTarget[3 * k + 1], P[2] + W->X[3 * i + 2] - W->pinTarget[3 * k + 2]); if (e > miss) miss = e;
    }
    out[2] = miss;
    int apart = 0; for (int i = 0; i < W->N - 1; i++) if (W->hooked[i] && fabs(cw_linking(W, i, i + 1)) < 0.5) apart++;
    out[3] = apart;
    double mp = 0; for (int i = 0; i < W->N - 1; i++) { double d = len3(W->X[3 * i + 3] - W->X[3 * i], W->X[3 * i + 4] - W->X[3 * i + 1], W->X[3 * i + 5] - W->X[3 * i + 2]) / W->PITCH; if (d > mp) mp = d; }
    out[4] = mp;
}
CW_API void cw_step(World *W, int frames) { for (int f = 0; f < frames; f++) stepFrame(W); }
CW_API void cw_relax(World *W, int frames) {          /* settle the starting overlaps with gravity off and heavy damping, then restore */
    double g = W->g; W->g = 0; W->relaxing = 1;
    for (int f = 0; f < frames; f++) stepFrame(W);
    W->g = g; W->relaxing = 0; memset(W->V, 0, sizeof(double) * 3 * W->N); memset(W->Om, 0, sizeof(double) * 3 * W->N);
}
/* the step the guard last left behind: used by the tab to know a hook was held back */
CW_API void cw_reset_guard(World *W) { W->haveSnap = 0; W->sinceRevert = 99; memset(W->kstall, 0, sizeof(int) * W->N); memset(W->blkF, 0, sizeof(int) * W->N); memset(W->kdPrev, 0, sizeof(double) * W->N); W->dPrev = 0; }
