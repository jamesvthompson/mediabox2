"""Boundaries between managed projects, trusted source files and public previews."""
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest import TestCase
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'lib'))
import compose
import stacks
import worker


class Projects(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.folder = base/'project'
        self.folder.mkdir()
        (self.folder/'compose.yaml').write_text('services: {}')
        self.spec = dict(path=str(self.folder),files=['compose.yaml'],envFile='',profiles=[])
        self.body = dict(**self.spec,stack='garage',operation='register')
        self.model = dict(name='garage',services=dict(web=dict(image='example',
            environment={'PRIVATE':'fixture-only'},ports=[dict(target=80,published='8080')])))
        for active in (patch.dict(os.environ,MB_PROJECTS=json.dumps([str(self.folder)])),
                       patch.object(compose,'STORE',base/'state'),
                       patch.object(stacks,'ROOT',base/'appdata')):
            active.start()
            self.addCleanup(active.stop)

    def test_approval_and_file_boundaries(self):
        (self.folder/'linked').symlink_to(self.folder/'compose.yaml')
        for changes in [dict(path='/etc'),dict(files=['../compose.yaml']),dict(files=['linked']),
                        dict(files=['/etc/passwd']),dict(envFile='../.env'),dict(profiles=['--file']),
                        dict(files=['compose.yaml','compose.yaml'])]:
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                compose.validate_spec(dict(self.spec,**changes))
        for name in ('mediabox-management','../escape','UPPER','-p','/',''):
            with self.assertRaises(ValueError):
                stacks.validate(name)

    def test_report_unhealthy_without_exposing_container_variables(self):
        line = '\t'.join(json.dumps(v) for v in ['garage',str(self.folder),'web','False',
                                                'running','8080/tcp','Up 5 minutes (unhealthy)'])
        with patch.object(stacks.engine,'run',return_value=line):
            groups=stacks.inventory()
        self.assertEqual(groups['garage']['services']['web']['state'],'unhealthy')
        with self.assertRaises(ValueError):
            stacks.check_owner('other',self.folder,groups)
        with self.assertRaises(ValueError):
            stacks.check_owner('garage',self.folder.parent,groups)

    def test_registration_never_deploys_and_failed_config_is_private(self):
        with patch.object(stacks,'inventory',return_value={}),patch.object(compose,'call') as call:
            call.return_value=json.dumps(self.model)
            reply,plan=compose.review(self.body)
            self.assertNotIn('fixture-only',json.dumps(reply))
            compose.apply(plan)
            self.assertTrue(all(c.args[2][0]=='config' for c in call.call_args_list))
            self.assertNotIn('fixture-only',json.dumps(compose.overview()))
            sensitive=[]
            with patch('builtins.print'):
                compose.action(dict(stack='garage',action='logs'),sensitive)
            self.assertNotIn('fixture-only',worker.public_output('fixture-only',sensitive))
        with patch.object(compose.subprocess,'run',return_value=Mock(returncode=1,stderr='fixture-only')):
            with self.assertRaises(ValueError) as caught:
                compose.render('garage',self.spec)
            self.assertNotIn('fixture-only',str(caught.exception))

    def test_stale_plan_and_cross_project_restore_fail_before_mutations(self):
        with patch.object(stacks,'inventory',return_value={}),patch.object(compose,'render') as render, \
                patch.object(compose,'call') as call:
            render.return_value=self.model
            _,plan=compose.review(self.body)
            render.return_value=dict(self.model,services={'other':{}})
            with self.assertRaisesRegex(ValueError,'changed'):
                compose.apply(plan)
            render.return_value=self.model
            compose.apply(plan)
            stamp=compose.snapshot('garage',self.spec,dict(self.model,name='elsewhere'))
            with self.assertRaisesRegex(ValueError,'match'):
                compose.review(dict(stack='garage',operation='restore',backup=stamp))
            call.assert_not_called()

    def test_only_probe_new_fixed_ipv4_ports(self):
        self.model['services']['web']['ports'].extend([dict(target=90),dict(target=800,published='3100-3110')])
        with patch.object(compose.engine,'check_ports') as probe:
            compose.check_ports('garage',self.model,{'garage':{}})
            probe.assert_not_called()
            compose.check_ports('garage',self.model,{})
            ports=probe.call_args.args[0]['web']['ports']
            self.assertEqual(ports,[dict(target=80,published='8080',host_ip='0.0.0.0')])
