import unittest
import os
import shutil
from worker import Worker

class TestWorker(unittest.TestCase):
    def setUp(self):
        self.test_dir = "test_repo"
        os.makedirs(self.test_dir, exist_ok=True)
        # Create dummy output folders: 1, 2, 4, 5 (Missing 3)
        os.makedirs(os.path.join(self.test_dir, "output_1"))
        os.makedirs(os.path.join(self.test_dir, "output_2"))
        os.makedirs(os.path.join(self.test_dir, "output_4"))
        os.makedirs(os.path.join(self.test_dir, "output_5"))
        # Create a non-output folder
        os.makedirs(os.path.join(self.test_dir, "logs"))

    def tearDown(self):
        if os.path.exists(self.test_dir):
            shutil.rmtree(self.test_dir)

    def test_scan_modules(self):
        worker = Worker(self.test_dir, self.test_dir, [])
        existing, display_str = worker.scan_modules()

        self.assertEqual(existing, [1, 2, 4, 5])
        # Expected: "Available: 1-5, excluding 3"
        self.assertIn("Available: 1-5", display_str)
        self.assertIn("excluding 3", display_str)

    def test_scan_modules_complex_gaps(self):
        # Add more gaps: 1, 2, 4, 5, 8, 9, 12
        # Missing: 3, 6, 7, 10, 11
        os.makedirs(os.path.join(self.test_dir, "output_8"))
        os.makedirs(os.path.join(self.test_dir, "output_9"))
        os.makedirs(os.path.join(self.test_dir, "output_12"))

        worker = Worker(self.test_dir, self.test_dir, [])
        existing, display_str = worker.scan_modules()

        expected_missing = "3, 6-7, 10-11"
        self.assertIn(expected_missing, display_str)
        self.assertEqual(existing, [1, 2, 4, 5, 8, 9, 12])

if __name__ == '__main__':
    unittest.main()
