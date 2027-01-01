"""vis_guide.py - the guide of the Visualize tab (the Guide button, F1): what each stage is for and how to get from a model to a picture."""

GUIDE = """
<h2>Visualize</h2>
<p>Lit pictures and videos of a part or an assembly. Visualize works on <b>its own copy</b> of the model, so nothing you do here changes
the original.</p>

<h3>1. Bring in a model</h3>
<ul>
<li><b>From a part or an assembly that is on screen:</b> <b>Add &gt; Visualize: Preview / Render</b>.
It does not have to be saved first.</li>
<li><b>From an empty Visualize tab</b> (File &gt; New Visualize): <b>Import part or assembly...</b> lists what is open and lets you browse for
a .gpd or .gpa file. You can also drop a file on the page.</li>
<li><b>Import source...</b> in the bar shows another model in the same tab. The sun, the picture and video settings and the output folder
stay; the cameras, looks, floor and spot light start again, because they depend on the model.</li>
<li><b>Update from original</b> reads the same model again after you changed it. Looks, lights and cameras stay.</li>
<li><b>In a Workbench project</b> the model is the part or assembly wired into the block's Model cell, so the bar has one <b>Import</b>: it reads that wire
(nothing to choose) and takes the new version after one question. The project saves the block; there is no Visualize project of its own to save.</li>
</ul>

<h3>2. The three stages</h3>
<p>The ribbon across the top lists the steps in the order you do them: <b>Scene, Appearance, Environment, Spot light, Cameras</b>, then
<b>Previs</b> and <b>Preview</b>, then <b>Render</b>. A click on a step shows only that step's settings on the left; the 3D view stays where it is.
<b>Previs</b> and <b>Preview</b> are the two ways of looking: they switch the 3D view at once (the lit one, in teal, is the one you see), and Preview
opens its own settings on the left. The three stages are the views you look at:</p>
<table cellspacing="0" cellpadding="4">
<tr><td><b>Previs</b></td><td>The simple, fast view. Set up looks, lights and cameras here. It shows the cameras (the selected one in orange),
the sun (yellow, with an arrow for the way its light travels) and the spot light (a lamp with its light cone).</td></tr>
<tr><td><b>Preview</b></td><td>A live lit view of the same scene: sky light, sun, shadows. Orbit freely or look through a camera.</td></tr>
<tr><td><b>Render</b></td><td>The finished picture or video, ray traced. This is the slow, accurate one, written to a file.</td></tr>
</table>
<p>In the 3D view the left button turns, the wheel zooms and the middle button pans. The view cube (top right) turns the view to a side, an edge or a corner, and the
compass (bottom left) shows the axes.</p>

<h3>3. Looks, lights and floor</h3>
<ul>
<li><b>Appearance:</b> one block for each body. Colour; Metallic (0 paint or plastic, 1 bare metal) and Roughness (0 mirror-like, 1 matt),
both typed as numbers from 0 to 1. They come from the part: its <b>Display</b> tab (colour, metallic, roughness), else its material. In an
assembly the component's own Display setting wins over its part's. What you set here wins over all of that, and <b>Restore original</b>
(or a right-click on one box) takes it back; the button's tip says what was set here. <b>Update from original</b> brings a changed part look in
and keeps what you set here.</li>
<li><b>Surface wear</b> (in each body's and each group's box): <b>Rust</b> treats the colour, metallic and roughness as bare metal that rusts;
<b>Painted wear</b> treats them as paint that chips (edges first) and shows rusty metal. <b>Amount</b> is the share of the surface that is worn,
counted over the whole group; <b>Pattern size</b> and <b>Seed</b> change the pattern, and <b>Edge wear</b> (paint) how much sooner edges wear.
Crevices, edges and up-facing faces go first. A group shares its wear like its colour.</li>
<li><b>Environment:</b> date, clock time, UTC offset, latitude and longitude give the real position of the sun; the readout shows its height
and direction. <b>Computer date and time</b> takes the date, the time and the UTC offset from the clock, and <b>Place</b> sets the
latitude, longitude and UTC offset of a city (Mesa, Phoenix, Tucson, Los Angeles, London, Tokyo ...); typing other numbers makes it Custom. <b>North direction</b> says where north is in the model. <b>Sun shadows</b> off leaves only soft sky light. <b>Brightness</b> (%) is the strength of the sun; <b>Even light</b> (%)
adds a plain white light from everywhere, useful at night or with the sun off.</li>
<li><b>Spot light:</b> where it is, the point it aims at, power (a typed number), cone angle and colour.</li>
<li><b>Scene &gt; Floor:</b> a flat plane under the model, off to begin with. <b>Auto</b> keeps it at the bottom of the model (the height box is greyed);
untick it to type a height. <b>Roughness</b> is a number from 0 (mirror) to 1 (matt). With the floor off the picture is the model alone, with nothing under it.</li>
<li><b>Scene &gt; Vertical orientation</b> stands the model on another side. A part drawn on the Front plane may need +Y.</li>
</ul>

<h3>4. Cameras</h3>
<ul>
<li>Move around until you like the view, then press <b>+</b> and choose <b>From the current view</b>. The same menu makes a standard camera
(Iso, Front, Top ...) that frames the whole model. <b>&#10005;</b> deletes the selected camera, <b>&#9650;</b> and <b>&#9660;</b> move it in the list,
and <b>&#8943;</b> exports the cameras to a file or imports them from one.</li>
<li>Select a camera, then <b>Look through</b> it, <b>Set from current view</b> to move it, or open <b>Camera details</b> to type its position,
target, roll and field of view. There too: <b>Move in the view</b> (drag cameras and the spot light with the mouse; hold X, Y or Z to lock a drag to that axis) and <b>Target lock</b>. <b>Roll</b> tilts the picture's horizon: 0 keeps the ground level, + turns the camera clockwise, - anticlockwise; it stays when the
camera is moved. A video path turns smoothly from one camera's roll to the next.</li>
<li>Double-click a name to rename it. The name becomes the file name of its picture.</li>
</ul>

<h3>5. A video</h3>
<ul>
<li>Tick two or more cameras. They are the keyframes, in the order of the list (&#9650; / &#9660;).</li>
<li><b>Video path</b> (a fold under the cameras): curved or straight, constant speed or a gentle start and stop, the length in seconds and the frames per second.</li>
<li>The bar under the 3D view scrubs along the path, in Previs and in Preview.</li>
</ul>

<h3>6. Render</h3>
<ul>
<li>The big <b>Render</b> button is at the bottom of the Render settings; the progress bar, the last picture and the log are under it.</li>
<li><b>Render items:</b> tick <b>Pictures</b> and / or <b>Video</b>. Pictures are taken of every camera ticked in the list under them (<b>All</b> and
<b>None</b> tick them all or none; these ticks are not the video keyframes of the Cameras page). With both ticked the pictures are made first, then the
video. <b>Quick previews</b> (<b>Quick still</b> of the selected camera, <b>Quick video</b>) are small and grainy and nothing is saved to your folder.</li>
<li><b>Picture size</b> and <b>Quality</b> (samples per pixel) set the time: it grows in proportion to pixels x samples. For a test use
Draft at 800 x 600; for a final picture High at 1920 x 1080 or more. Type any number in <b>Samples per pixel</b> (there is no upper limit) and Quality
switches to <b>Custom</b> by itself; choosing one of the presets sets the number, choosing Custom leaves it alone. The width and height have no upper limit of their own: a note under them says
what a big picture costs in memory, and the computer's memory is what stops a picture that is too big.</li>
<li><b>Exposure</b> in stops: + brighter, - darker. <b>Background:</b> <b>transparent</b> to begin with (a PNG with an alpha channel: nothing behind the model; the
sun and sky still light it), the sky, or a solid colour.</li>
<li><b>Video file</b> (when you render a video): <b>ProRes 4444 (.mov)</b> to edit, <b>WebM VP9</b> for a web page - both keep a transparent
background - or <b>Pictures in a folder</b> (a PNG sequence with transparency), which works on any computer. <b>MP4</b> plays anywhere but
has no transparency, so it is offered only with a sky or a solid colour. Only the kinds this computer can write are listed.</li>
<li><b>Remove single bright pixels</b> cleans the white speckles shiny metal can make. <b>Denoise</b> needs an NVIDIA graphics card.</li>
<li>Pictures and videos go to the project's own <b>output</b> folder unless you choose another one.</li>
</ul>
<table cellspacing="0" cellpadding="4">
<tr><td><b>F5</b></td><td>Still preview of the selected camera</td></tr>
<tr><td><b>F11</b></td><td>Render the selected camera</td></tr>
<tr><td><b>F12</b></td><td>Render all cameras</td></tr>
<tr><td><b>Ctrl+F12</b></td><td>Render the video (the kind chosen under Video file)</td></tr>
<tr><td><b>Esc</b></td><td>Stop</td></tr>
</table>

<h3>7. The project</h3>
<p>A Visualize project is a folder whose name ends in <b>.gpv</b>. It holds the settings, its own copy of the model (with every part of an
assembly) and the output folder, so it can be moved or sent to someone as it is. It is saved with <b>File &gt; Save</b>, or by itself at the
first render: beside the part or assembly, named after it. Open it again with <b>File &gt; Open Project Folder...</b></p>
<p><b>Project</b> in the bar also exports and imports the general settings (sun, spot light, floor, picture, quality, video) and the
cameras, to use them in another project.</p>

<h3>Speed and limits</h3>
<ul>
<li>The renderer is Mitsuba 3, a path tracer: light bounces as it does for a real camera. It runs as its own process, so a problem there
cannot close the program, and Stop ends it at once.</li>
<li>The first line of the log says how it runs: <b>cuda</b> is the graphics card, <b>llvm</b> the fast processor mode, <b>scalar</b> the slow one.</li>
<li>Looks are colour, roughness and metallic only: no glass, textures or bumps. The 3D view shows the colour; metallic and roughness are seen in
Preview and in the render.</li>
<li>Surface wear is seen only in the pictures and videos (<b>Quick still</b>, <b>Quick video</b> and <b>Render</b>), not in the live Previs or Preview view. It is made at the
start of each render (a few seconds for a small model, longer for a large one) and it changes colour, roughness and metallic only: there is no relief.
The finest speckle is as small as the cubes it is made of, which grow with the size of the model.</li>
<li>With a transparent background the floor is still a solid plane when it is on, and the picture has no shadow of its own on nothing:
turn the floor on to catch the shadow.</li>
<li>Curved faces are drawn from the same mesh as the 3D view, so a very close camera may show facets.</li>
<li>Sliders and boxes: a slider that is held down changes nothing in the view until you let go; a number typed in a box counts when you press Enter or
leave the box. Changing only the sun or a light does not draw the model again.</li>
<li><b>Preview pixels</b> (on the Preview page) sets how sharp the Preview is. The live view is drawn at the size of the window; when you stop moving, a
picture with that many pixels across is made and shown in its place, scaled to fit. Moving or turning shows the live view again.</li>
</ul>
"""
