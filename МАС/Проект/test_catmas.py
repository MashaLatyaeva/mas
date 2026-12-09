import unittest
from catmas import Simulation, scenario


class CatCareTests(unittest.TestCase):
    def reserved_simulation(self):
        sim = Simulation(scenario(cats=2, rounds=1), defense=True)
        job = next(iter(sim.tasks.values()))
        station = sim.stations['F1']
        job.state, job.station, job.token = 'reserved', station.id, 'test-token'
        station.lease = dict(job=job.id, cat=job.cat, token=job.token, until=5)
        return sim, station, job

    def test_owner_can_cancel_unused_reservation_and_retry(self):
        sim, station, job = self.reserved_simulation()
        station.receive(sim, dict(kind='RELEASE', src=f'C{job.cat}', data=dict(token=job.token)))
        self.assertIsNone(station.lease)
        self.assertEqual((job.state, job.station, job.token), ('waiting', None, None))
        sim.cats[job.cat].step(sim)
        sim.deliver()
        station.step(sim)
        sim.deliver()
        self.assertEqual(job.state, 'active')

    def test_owner_cannot_release_active_physical_service(self):
        sim, station, job = self.reserved_simulation()
        sim.start(job, station.id, job.token)
        lease = station.lease.copy()
        station.receive(sim, dict(kind='RELEASE', src=f'C{job.cat}', data=dict(token=job.token)))
        self.assertEqual(station.lease, lease)
        self.assertEqual(job.state, 'active')
        self.assertEqual(sim.trace[-1]['event'], 'REJECT_RELEASE')

    def test_release_without_current_lease_is_rejected(self):
        sim = Simulation(scenario(), defense=True)
        sim.stations['F1'].receive(sim, dict(kind='RELEASE', src='C0', data=dict(token='old')))
        self.assertEqual(sim.trace[-1]['event'], 'REJECT_RELEASE')

    def test_clean_workload_finishes_and_is_reproducible(self):
        cfg = scenario(3, cats=5, rounds=2)
        a = Simulation(cfg, defense=True)
        b = Simulation(cfg, defense=True)
        self.assertEqual(a.run(), b.run())
        self.assertEqual(a.trace, b.trace)
        self.assertEqual(a.metrics()['completion'], 1)
        self.assertEqual(a.metrics()['unsafe'], 0)

    def test_lost_grant_expires_instead_of_blocking_resource(self):
        sim = Simulation(scenario(4, loss=.2), defense=True)
        result = sim.run()
        self.assertGreater(result['dropped'], 0)
        self.assertGreater(result['completion'], .8)
        self.assertEqual(result['unsafe'], 0)
        self.assertTrue(any(e['event'] == 'LEASE_EXPIRED' for e in sim.trace))

    def test_hog_is_sanctioned_and_honest_cats_recover(self):
        cfg = scenario(2, scarce=True, attack='resource_hog')
        a, b = Simulation(cfg), Simulation(cfg, defense=True)
        x, y = a.run(), b.run()
        self.assertGreater(y['honest_completion'], x['honest_completion'])
        self.assertIn(0,b.quarantine)
        self.assertEqual(y['unsafe'],0)

    def test_forged_release_cannot_revoke_another_cats_lease(self):
        sim = Simulation(scenario(5, cats=12, scarce=True, attack='forged_release'), defense=True)
        r = sim.run()
        self.assertTrue(sim.attack_sent)
        self.assertTrue(any(e['event']=='REJECT_RELEASE' for e in sim.trace))
        self.assertFalse(any(e['event']=='UNAUTHORIZED_RELEASE' for e in sim.trace))
        self.assertEqual(r['unsafe'],0)

    def test_priority_claim_is_not_authoritative(self):
        sim = Simulation(scenario(6, attack='priority_lie'),policy='need_age',defense=True)
        sim.run()
        self.assertTrue(any(e['event']=='CORRECT_PRIORITY' for e in sim.trace))
        for s in sim.stations.values():
            for key, priority in s.queue.items():
                self.assertEqual(priority,sim.tasks[key].priority)

    def test_station_outage_aborts_physical_service(self):
        sim = Simulation(scenario(1, cats=12, scarce=True, attack='station_outage'),defense=True)
        self.assertEqual(sim.run()['unsafe'],0)
        self.assertTrue(any(e['event']=='INTERRUPT' for e in sim.trace))

    def test_both_mechanisms_are_real_message_paths(self):
        for mech in ('central','distributed'):
            sim = Simulation(scenario(), mechanism=mech, defense=True)
            sim.run()
            center_used = any(e['event']=='SEND' and e['dst']=='A' for e in sim.trace)
            self.assertEqual(center_used,mech=='central')
            self.assertEqual(sim.metrics()['unsafe'],0)


if __name__ == '__main__':
    unittest.main()
