# Linked standalones (WB-11)

A Part or Assembly block can be **saved as a linked standalone**: a `.gpd` / `.gpa` file that its project rewrites whenever the project is saved and the block changed.
Another project drops the file on its Workbench (or inserts it into an assembly) and **follows** it: a read-only copy is kept inside that project, renewed when the file changes.
To edit it, **Open original project** opens the project that made it, at the block.

Asked for by Ian on 2026-12-23: 08:56 ("when an assembly or part is saved, it is linked ... when a project imports a part or assembly it is linked"), 09:03 (the origin project / standalone / using project description with the edit path), 09:06 ("go ahead and create the code for it ... I will run the tests locally, then confirm with you for dev push").

![the flow](1-flow.png)

| Picture | Shows |
|---|---|
| `2-origin-project.png` | project A with a block that says `published` |
| `3-using-project.png` | project B with the block that says `linked`, wired into an assembly |
| `4-after-change-and-lost.png` | B after A saved a change (the assembly's Parts cell says refresh, nothing solved), and a block whose file was moved (`link lost`) |
| `5-menus.png` | the block menu: ordinary, published, linked |
| `6-follow-or-copy.png` | the question when a linked file is inserted into an assembly |

Code: `dev_addons/workbench/wb_linked.py` (new), hooks in `wb_tab.py` (save, open, tab shown, a 2.5 s look at the file times, menu), `wb_parts.py` (open original, file sources, the Insert question), `wb_import.py`, `wb_canvas.py` (the tag), and in the core `assembly.py` (`link_files`, `lost_text`, `edit_note`) and `asm_model.py` (`embed_part(..., extra=)`).
Test: `test_wb_linked.py`. Word record: `11_Linked_Standalones.docx`.
Run on the laptop 2026-12-23 (candidate `lnk1-cfcb007`, 94 checks pass); pushed to `dev` at Ian's word. See ISSUES WB-11 and WB-12.
