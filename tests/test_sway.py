"""Isolated swatches exercise edge, pose, solver and renderer failures without client art."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image

TOOLS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0,str(TOOLS))
from part_checks import border_runs, review_cutouts

spec = importlib.util.spec_from_file_location("sway", TOOLS / "bake-sway.py")
sway = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sway)
solver = all(importlib.util.find_spec(m) for m in ("pymunk","skia"))


class Swatch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        pixels = np.zeros((52,140,4),np.uint8)
        pixels[20:33,7:132] = (228,114,76,255)
        pixels[19:24,8:15] = (255,255,255,255)
        self.alpha = pixels[:,:,3]
        Image.fromarray(pixels).save(self.path / "ribbon.png")
        Image.new("RGBA",(28,64),(72,155,151,255)).save(self.path/"base.png")
        self.settings = dict(isolated=True, tip=[.94,.5], gust=[[0,0],[5,4],[12,-2],[18,0]])
        self.layer = dict(id="ribbon",role="part",parent="stem",image="ribbon.png",
                          pin=[.08,.5],sway=self.settings)
        self.shot = dict(at=0,fx=[],layers=[dict(id="stem",role="actor",image="base.png"),
                                           self.layer])
        self.plan = dict(width=160,height=90,fps=24,duration=1,bpm=80,hasVocals=False,
                         colors=["#ffffff","#000000","#888888","#fccecc"],shots=[self.shot])

    def invoke(self, script, dest, status=0):
        (self.path/"raw.json").write_text(json.dumps(self.plan))
        cmd = "node" if script.endswith("cjs") else sys.executable
        r = subprocess.run([cmd, TOOLS/script, "raw.json", dest],cwd=self.path,text=True,capture_output=True)
        self.assertEqual(status, r.returncode, r.stdout+r.stderr)
        return r

    def test_cut_edge_detaches_from_root(self):
        self.assertEqual({},border_runs(self.alpha,[.1,.5]))
        self.assertEqual({"right":13},border_runs(self.alpha[:,:106],[.1,.5]))
        self.assertEqual({},border_runs(self.alpha[:,8:],[0,.5]))
        self.layer["crop"] = [0,0,140,29]
        notes = []
        review_cutouts([self.shot],self.path,lambda *row:notes.append(row))
        self.assertEqual(notes[0][0],"cutoutEdge")
        self.layer["edgeReason"] = "occluded by rim"
        review_cutouts([self.shot],self.path,lambda *row:notes.append(row))
        self.assertEqual(len(notes),1)

    def test_no_silent_fallback_to_still(self):
        r = self.invoke("render.cjs","silent.mp4",1)
        self.assertIn("bake-sway.py",r.stderr)
        self.assertFalse((self.path/"silent.mp4").exists())

    def test_pinned_mesh_has_no_slip_at_rest(self):
        root,tip = 5+23j,105+26j
        uv = np.array([root,tip,124+2j,15+31j,4+18j])
        np.testing.assert_allclose(sway.skin(uv,root,tip,[0]*5),uv,atol=1e-9)
        swung = sway.skin(uv,root,tip,[0,.1,.18,.24,.2])
        self.assertAlmostEqual(swung[0],root)
        self.assertGreater(abs(swung[1]-tip),5)

    @unittest.skipUnless(solver,"Install the optional Pymunk and Skia extras")
    def test_simulation_is_repeatable_bounded_and_delayed(self):
        k = sway.simulate(self.settings,24,24)
        np.testing.assert_array_equal(k,sway.simulate(self.settings,24,24))
        self.assertTrue((k[:,0] == 0).all())
        self.assertLess(np.max(abs(np.diff(k,axis=1))),np.deg2rad(10))
        self.assertGreater(np.max(abs(k[:,-1])),.06)
        self.assertGreater(np.argmax(k[:,-1]),5)
        self.assertFalse(sway.simulate(dict(gust=[[0,0],[12,0]]),24,24).any())
        with self.assertRaises(ValueError):
            sway.simulate(dict(gust=[[0,0],[24,6]]),24,24)

    @unittest.skipUnless(solver,"Install the optional Pymunk and Skia extras")
    def test_transparent_sequence_roundtrip(self):
        r = self.invoke("bake-sway.py","baked.json")
        self.assertGreater(json.loads(r.stdout)[0]["peakDegrees"],3)
        layer = json.loads((self.path/"baked.json").read_text())["shots"][0]["layers"][1]
        self.assertNotIn("sway",layer)
        self.assertEqual([120.4,0],layer['cels'][0]['tipOffset'])
        self.assertTrue(any(abs(c['tipOffset'][1])>2 for c in layer['cels']))
        self.assertEqual(list(range(24)),[c["frame"] for c in layer["cels"]])
        self.assertEqual(len(list(self.path.glob("baked-frames-*/*.png"))),24)
        with Image.open(self.path/layer["cels"][0]["image"]) as i:
            self.assertEqual(i.mode,"RGBA")
            self.assertLess(np.mean(np.asarray(i)[:,:,3]),100)
        data=json.loads((self.path/"baked.json").read_text())
        data["shots"][0]["motionParts"]=["ribbon"]
        (self.path/"tracked.json").write_text(json.dumps(data))
        rr = subprocess.run(["node",TOOLS/"render.cjs","tracked.json","test.mp4","--trace","trace.json"],
                            cwd=self.path,text=True,capture_output=True)
        self.assertEqual(rr.returncode,0,rr.stderr)
        marker=json.loads((self.path/"trace.json").read_text())["shots"]["1"]
        self.assertEqual(len(set(map(tuple,marker["pins"]["ribbon"]))),1)
        self.assertGreater(len(set(map(tuple,marker["parts"]["ribbon"]))),5)
        self.invoke("bake-sway.py","baked.json",2)

    @unittest.skipUnless(solver,"Install the optional Pymunk and Skia extras")
    def test_flattened_or_truncated_sources_refused(self):
        self.shot["layers"][0]["image"]="ribbon.png"
        self.assertIn("同一张",self.invoke("bake-sway.py","bad.json",2).stderr)
        self.shot["layers"][0]["image"]="base.png"
        self.settings["isolated"] = False
        self.assertIn("独立", self.invoke("bake-sway.py","bad.json",2).stderr)
        self.settings["isolated"] = True
        self.layer["crop"] = [0,0,140,29]
        self.assertIn("截断", self.invoke("bake-sway.py","bad.json",2).stderr)
        self.layer.pop("crop")
        Image.new("RGB",(140,52),"red").save(self.path/"ribbon.png")
        self.assertIn("透明", self.invoke("bake-sway.py","bad.json",2).stderr)
        self.assertFalse(list(self.path.glob("bad*")))

