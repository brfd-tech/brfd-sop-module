"""The 0003 migration puts SOGs made under the numbering restart back on their current numbers. Fictional data."""
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class RestoreCurrentNumbersTests(TransactionTestCase):
    before = [("sop", "0002_sections")]
    after = [("sop", "0003_keep_current_numbers")]

    def setUp(self):
        executor = MigrationExecutor(connection)
        executor.migrate(self.before)
        apps = executor.loader.project_state(self.before).apps
        Section, Sop = apps.get_model("sop", "Section"), apps.get_model("sop", "Sop")
        OldNumber = apps.get_model("sop", "OldNumber")
        s4 = Section.objects.get(number=4)

        def make(seq, olds):
            sop = Sop.objects.create(section=s4, sequence=seq, number=f"4.{seq}", title=f"Fictional {seq}")
            for n in olds:
                OldNumber.objects.create(sop=sop, number=n)
            return sop.pk

        self.ids = {
            "simple": make(1, ["4.2.10"]),        # goes back to 4.2.10
            "swap": make(2, ["4.1"]),             # 4.1 is freed by "simple" moving, so this goes to 4.1
            "two_olds": make(3, ["4.5", "4.6"]),  # ambiguous: stays 4.3
            "other_section": make(4, ["5.1.3"]),  # wrong section: stays 4.4
            "taken": make(5, ["4.3"]),            # 4.3 is kept by "two_olds": stays 4.5
            "none": make(6, []),                  # nothing to do: stays 4.6
        }
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(self.after)
        self.apps = executor.loader.project_state(self.after).apps

    def tearDown(self):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(executor.loader.graph.leaf_nodes())

    def test_numbers_restored_only_when_safe(self):
        Sop = self.apps.get_model("sop", "Sop")
        OldNumber = self.apps.get_model("sop", "OldNumber")
        number = {k: Sop.objects.get(pk=pk).number for k, pk in self.ids.items()}
        self.assertEqual(number, {"simple": "4.2.10", "swap": "4.1", "two_olds": "4.3",
                                  "other_section": "4.4", "taken": "4.5", "none": "4.6"})
        self.assertFalse(OldNumber.objects.filter(number__in=["4.2.10", "4.1"]).exists())
        self.assertTrue(OldNumber.objects.filter(number="4.3").exists())
        self.assertEqual(Sop.objects.get(pk=self.ids["simple"]).sort_key, "00004.00002.00010")
        ActivityLog = self.apps.get_model("sop", "ActivityLog")
        self.assertEqual(ActivityLog.objects.filter(action="number-restored").count(), 2)
