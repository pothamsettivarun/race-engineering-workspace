import unittest

import numpy as np

from brush_transfer import limits, maneuvers, metrics, reference
from brush_sensor import Channel
from brush_dynamic import Bank
from test_brush_load import archive


class TransferTests(unittest.TestCase):
    def test_trial_peaks_and_exact_rank(self):
        x=np.zeros((39,12,2))
        x[:,5,0]=-np.arange(39)
        x[:,7,1]=np.arange(39)*2
        bound,k=limits(x)
        self.assertEqual(k,38)
        np.testing.assert_equal(bound,[37,74])
        with self.assertRaises(ValueError):
            limits(x[:18])
        out=metrics(x,np.zeros((12,2)),bound)
        np.testing.assert_allclose(out['peak_coverage'],[38/39]*2)
        np.testing.assert_allclose(np.square(out['rmse_n']),np.square(out['systematic_rms_n'])+
                                   np.square(out['scatter_rms_n']))

    def test_paired_discrepancy(self):
        x=np.ones((4,12,2))*[1.,2.]
        z=np.zeros((12,2))
        a,b=[metrics(x,t,np.array([1.,2.])) for t in (z,z-3)]
        self.assertEqual(a['scatter_rms_n'],b['scatter_rms_n'])
        self.assertEqual(b['systematic_rms_n'],[4.,5.])
        self.assertEqual(b['peak_coverage'],[0.,0.])

    def test_complete_support_and_blind_maneuvers(self):
        bank=Bank.from_sweeps(archive(),1)[0]
        for r in maneuvers().values():
            self.assertNotIn('fx_n',r)
            self.assertEqual(reference(bank,r,(Channel(),Channel()),30.).shape,(12,2))
            with self.assertRaises(ValueError):
                reference(bank,r,(Channel(15),Channel()),30.)
