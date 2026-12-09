import unittest
from run_batches import parse_results


class BatchValidationTests(unittest.TestCase):
    def test_named_topics_map_to_correct_positions(self):
        labels, duplicates = parse_results({'results':['1|M|reliability:M','0|P|ui_design:P;interface_motion:P']},2)
        self.assertEqual(labels[0], 'X'*11+'PPP')
        self.assertEqual(labels[1], 'XXM'+'X'*10+'M')
        self.assertEqual(duplicates,0)

    def test_mixed_evidence_combines_without_double_counting(self):
        labels, duplicates = parse_results({'results':['0|Z|pricing_paywalls:P;pricing_paywalls:M;support:U;support:P']},1)
        self.assertEqual(labels[0][4],'Z')
        self.assertEqual(labels[0][8],'U')
        self.assertEqual(duplicates,2)

    def test_missing_and_repeated_indices_rejected(self):
        for lines in [['0|P|'],['0|P|','0|M|']]:
            with self.assertRaises(ValueError):
                parse_results({'results':lines},2)

    def test_unknown_topics_and_missing_overall_rejected(self):
        for line in ['0|P|made_up:P','0|X|','0|M|support:X']:
            with self.assertRaises(ValueError):
                parse_results({'results':[line]},1)


if __name__=='__main__':
    unittest.main()
