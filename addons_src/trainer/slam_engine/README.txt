SLAM engine of the Trainer's "SLAM map dots" option (lidar_slam.py uses it).

These six files are the engine of the stand-alone program "SLAM testing" (Ian's folder
E:\school\MAE 551\Final Report\slam testing), copied here unchanged so that the option has no
other place to look for it:  st_core.py (placing the pictures, the fused map, the see-through
check), st_dots.py (which map dots a picture gets), st_run.py (one recording, kept maps),
st_product.py (the maps of all recordings, several at a time) and st_project.py (reading an
Annotator project) and st_vo.py (what two pictures say about how the rig moved: st_core loads it
when it places a recording).  The program and this folder must stay the same engine: when the engine
changes there, copy the six files here again (and change nothing in them here).  Their md5 at
the time of copying:

    c0dce6fbe4b154e08b784a0c3515620b  st_core.py
    7f64dd6b6c1099ec5a511a17aad6d9c2  st_dots.py
    4fb1862644b1cc77258c8766020bd617  st_product.py
    11e79deb898336c7f8a523ff127517b3  st_project.py
    4e57c2096f4e2bee727977d274ed069a  st_run.py
    f79d813ef6baf1452271fad636069f8b  st_vo.py

They need numpy, scipy and Pillow (all in OpenPara's Python).  Nothing here starts by itself:
lidar_slam.py puts this folder on the path when the option is on and a run asks for it.
