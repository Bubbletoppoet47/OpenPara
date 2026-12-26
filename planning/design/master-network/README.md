# One Master per network of blocks (CFG-18)

Asked for by Ian, 2026-12-25 (22:13 to 23:17, agreed 23:33 "I am agree with your choices. go for it"). Builds on `planning/design/master-sheet/` (CFG-12, CFG-16). Record: `planning/design/handoff/21_Master_One_Per_Network.docx`.

## What was decided

- A network is every Part, Assembly, Truss, Fencing and Chain block that is wired to another, in either direction. It has one Master; unrelated chains get a Master each.
- Names are global in the network. What is picked and what is suppressed is local to each assembly's own tab.
- A block has exactly one owner. A second Master is refused, not merged.
- Every assembly gets a tab (middle ones too); Truss, Fencing and Chain blocks pass the names through.
- Component suppression (`x:`) columns appear by themselves (default FALSE); mate suppression (`m:`) columns only when added.

## Pictures

1. `1-network.png`: one Master wired to two start parts, two gates, and Yard after Gate A.
2. `2-master-tab.png`: the Master tab with its Network table.
3. `3-gate-b-tab.png`: Gate B's tab with the Part picks and Suppress component bands.
4. `4-two-masters.png`: two Masters in one network: the Update Project line and the red light.
5. `5-refused.png`: the refusal text.
6. `ribbon_now.png`, `ribbon_mock.png`: the Sheets window Data page, now and with a proposed Master group (placeholder icons; held for Ian's pick).

## Code and tests

`dev_addons/workbench/wb_master.py` (`network_of`, `claims`, `other_masters`, `why_not_join`, `one_owner_problems`, `write_network`), `wb_project.py` (`why_not_link`), `wb_tab.py` (`run_plan(notes=)`, `block_light`), `wb_partsheet.py` (`missing_names`, `note_missing`), `dev_addons/sheets/sh_partlink.py` (bands), `asm_model.py` (`_drop_cfg_cols`), `cfg_link.py` (skipped-column text). Tests: `test_wb_master_net.py` (new), `test_wb_master.py`, `test_wb_master_gen.py`, `test_wb_master_truss.py` (changed on purpose to the new rule).

## Limits

See CFG-18 in `planning/ISSUES.md`.
