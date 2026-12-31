import copy
import tempfile
import unittest
from pathlib import Path

from server import atomic_json
import wheel_views
import workspace_backup


class ViewTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.data = self.root/'data'
        self.v = dict(version=2,mode='wheels',pins=['height','velocity'],angles=True,driver=False,
                      formula='Diagonal',width=25,bin=1,bounds=[12,26],span=2,timed=True,owner=0,
                      sources=[dict(sha='a'*64,lap=2,cursor=17,zero=12,distance=16.1,origin=16.,gap=False)],
                      event=None,order=['RRrideHeight','LFshockVel'],scales={'LFshockVel':[-200,200]},
                      lock=True,filter='native',detector='m5-1')

    def save(self,name):
        return wheel_views.save(self.data,dict(name=name,settings=copy.deepcopy(self.v)),atomic_json)

    def test_revisions_survive_offline_backup_and_restore(self):
        a = self.save('Turn 7')
        self.v['order'].reverse()
        b = self.save('turn 7')
        self.assertEqual([a['revision'],b['revision']],[1,2])
        workspace_backup.create(self.data,self.root/'backup')
        self.save('Turn 7')
        workspace_backup.restore(self.root/'backup',self.root/'restored')
        self.assertEqual(wheel_views.library(self.root/'restored')['views'],[b,a])

    def test_wrong_version_unbounded_settings_unknown_fields_and_invalid_numbers(self):
        for field,value in [('version',3),('width',False),('bounds',[1,1]),('scales',{'LFshockVel':[0,float('inf')]}),
                            ('order',['Brake','Brake']),('owner',1),('filter','smooth'),('data',[1.,2.])]:
            with self.subTest(field=field),self.assertRaises(ValueError):
                wheel_views.validate(dict(self.v,**{field:value}))
        self.assertFalse(self.data.exists())

    def test_corrupt_revision_does_not_hide_other_views_or_allow_overwrite(self):
        a = self.save('Baseline')
        path = self.data/'wheel_views'/'bad.json'
        path.write_text('{',encoding='utf8')
        self.assertEqual(wheel_views.library(self.data),dict(views=[a],unreadable=1))
        with self.assertRaises(ValueError):
            self.save('Baseline')
        self.assertEqual(path.read_text(),'{')
