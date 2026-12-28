"""Exercise the director CLI with planned poses and evaluated transforms."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / "scripts/storyboard-lint.py"


class MotionReview(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.shot = dict(at=0, action="鞋尖触水", role="试探", framing="近景", motif="水",
                         camera="固定", animated=True, poseId="step", sceneMode="2d",
                         sceneAction="涟漪散开", accents=[dict(frame=1, via="action", event="触水")],
                         motionParts=["left", "right"],
                         keyPoses=["下探", "触水", "收回"], contactFrames=[1])
        self.data = dict(actorScale=[1, 1, 1], cameraScale=[1, 1, 1],
                         parts=dict(left=[[0, 0, 0], [0, 4, 8], [0, 0, 0]],
                                    right=[[3, 0, 0], [3, -1, 0], [3, 1, 0]]),
                         contacts=[dict(frame=1, point=[40, 50], surfaceY=50,
                                        reaction=[1, 40, 50])])

    def check(self, trace=True, status=1):
        plan = dict(fps=10, duration=getattr(self, "duration", .3), shots=[self.shot])
        (self.root/'plan').write_text(json.dumps(plan))
        args = [sys.executable, str(CLI), 'plan', '--director', '--strict']
        if trace:
            (self.root/'trace').write_text(json.dumps(dict(fps=10, shots={'1': self.data})))
            args += ['--motion', 'trace']
        r = subprocess.run(args, cwd=self.root, capture_output=True, text=True)
        self.assertEqual(r.returncode, status, r.stderr or r.stdout)
        if status == 2:
            return r.stderr
        return {n['code'] for n in json.loads(r.stdout)['notes']}

    def test_missed_action_even_without_parts(self):
        for key in ('motionParts', 'keyPoses', 'contactFrames'):
            del self.shot[key]
        self.shot['animated'] = False
        self.assertIn('unmarkedAction', self.check(False))
        self.shot.update(action="背影静候", stillReason="刻意停顿")
        self.check(False, 0)

    def test_shared_translation_and_rotation(self):
        self.data['parts']['left'] = [[0, 0, 0], [2, 3, 0], [3, 4, 90]]
        self.data['parts']['right'] = [[3, 0, 0], [5, 3, 0], [3, 7, 90]]
        self.assertIn('rigidParts', self.check())

    def test_zoom_returns_to_start_and_motivated_move(self):
        self.data['actorScale'] = [1, 1.217, 1]
        self.assertIn('actorScale', self.check())
        self.shot['depthReason'] = '人物向机位迈步后退回'
        self.check(status=0)
        self.shot.pop('depthReason')
        self.data['cameraScale'] = [1, 1.217, 1]
        self.assertIn('fixedCamera', self.check())
        self.shot.update(camera='push', cameraReason='揭示足尖')
        self.check(status=0)

    def test_contact_point_and_reaction(self):
        self.check(status=0)
        self.data['contacts'][0].update(surfaceY=85, reaction=[2, 12, 50])
        self.assertTrue({'contactGap', 'reaction'} <= self.check())
        self.data['contacts'] = []
        self.assertIn('missingContact', self.check())

    def test_missing_bad_or_frozen_tracks(self):
        del self.data['parts']['left']
        self.assertIn('missingPart', self.check())
        self.data['parts']['left'] = [[0, 0, 0]]*3
        self.assertIn('staticPart', self.check())
        self.data['actorScale'] = [1, 1]
        self.assertIn('镜头 1 actorScale 需 3 帧', self.check(status=2))
        self.data.clear()
        self.assertIn('missingScale', self.check())

    def test_trace_exposes_unmarked_motion(self):
        self.shot = dict(at=0, action="静候", animated=False, camera="固定")
        self.data['parts']['right'] = self.data['parts']['left']
        self.assertTrue({'unmarkedAction', 'rigidParts'} <= self.check())

    def test_exact_cycle(self):
        self.shot.update(action='发梢摆动', motionParts=['left'], contactFrames=[])
        self.data = dict(actorScale=[1]*3, cameraScale=[1]*3,
                         parts=dict(left=[[0,0,0],[1,2,0],[0,1,0]]))
        self.check(status=0)
        self.duration = .9
        self.data['parts']['left'] *= 3
        self.data['actorScale'] *= 3
        self.data['cameraScale'] *= 3
        self.assertIn('motionLoop', self.check())

    def test_bad_contact_and_required_feedback(self):
        self.shot['reactionRequired'] = True
        self.data['contacts'][0].pop('reaction')
        self.assertIn('reaction', self.check())
        self.shot['contactFrames'] = [3]
        self.check(status=2)

    def test_animation_markers_and_exemptions(self):
        self.shot.update(keyPoses=['触水'], motionParts=[])
        self.assertTrue({'poses', 'motionParts'} <= self.check(False))
        self.shot.update(animated=False, stillReason='固定', motionParts=['foot'])
        self.assertIn('unmarkedAction', self.check(False))
