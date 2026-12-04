import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from storage import MAX_LITERS, ReadingChangedError, ReadingStore, format_volume, parse_volume


class VolumeTests(unittest.TestCase):
    def test_formats_round_trip_without_rounding(self):
        for text, liters in (("0", 0), (" 2,3 ", 2300), ("7.045", 7045), ("999999999,999", MAX_LITERS)):
            with self.subTest(text=text):
                self.assertEqual(parse_volume(text), liters)
                self.assertEqual(parse_volume(format_volume(liters)), liters)

    def test_rejects_invalid_volume(self):
        for text in ("", "-1", "1,0001", "1e2", "1,2.3", "1000000000", "NaN"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_volume(text)


class ReadingStoreTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "nested" / "readings.sqlite3"
        self.store = ReadingStore(self.path)
        self.first_day = date(2026, 10, 1)
        self.middle_day = date(2026, 10, 15)
        self.last_day = date(2026, 11, 1)

    def test_saves_after_reopening_and_sorts_by_date(self):
        last_id = self.store.add(self.last_day, 3000, 6000)
        first_id = self.store.add(self.first_day, 1000, 2000)
        middle_id = self.store.add(self.middle_day, 2500, 3500)

        rows = ReadingStore(self.path).all()
        self.assertEqual([row.id for row in rows], [last_id, middle_id, first_id])
        self.assertEqual((rows[1].cold, rows[1].hot), (2500, 3500))

    def test_duplicate_and_out_of_range_leave_existing_data(self):
        self.store.add(self.first_day, 1000, 2000)
        with self.assertRaises(ValueError):
            self.store.add(self.first_day, 1200, 2400)
        with self.assertRaises(ValueError):
            self.store.add(self.last_day, 1200, MAX_LITERS + 1)
        self.assertEqual([(row.day, row.cold) for row in self.store.all()], [(self.first_day, 1000)])

    def test_backdating_checks_both_meters_against_both_neighbors(self):
        self.store.add(self.first_day, 1000, 2000)
        self.store.add(self.last_day, 3000, 6000)

        for cold, hot in ((999, 3000), (1000, 1999), (3001, 3000), (3000, 6001)):
            with self.subTest(cold=cold, hot=hot), self.assertRaises(ValueError):
                self.store.add(self.middle_day, cold, hot)

        self.store.add(self.middle_day, 1000, 6000)
        self.assertEqual(len(self.store.all()), 3)

    def test_edits_values_and_moves_date(self):
        self.store.add(self.first_day, 1000, 2000)
        original, = self.store.all()

        self.store.update(original, self.first_day, 1500, 2200)
        corrected, = self.store.all()
        self.store.update(corrected, self.middle_day, 1600, 2400)

        row, = self.store.all()
        self.assertEqual((row.id, row.day, row.cold, row.hot), (original.id, self.middle_day, 1600, 2400))

    def test_rejected_edit_keeps_original_reading(self):
        self.store.add(self.first_day, 1000, 2000)
        self.store.add(self.last_day, 3000, 6000)
        later, earlier = self.store.all()

        with self.assertRaises(ValueError):
            self.store.update(later, earlier.day, 1500, 3000)
        with self.assertRaises(ValueError):
            self.store.update(later, later.day, 900, 3000)
        self.assertEqual(self.store.all(), [later, earlier])

    def test_stale_selection_cannot_overwrite_or_delete_a_newer_edit(self):
        self.store.add(self.first_day, 1000, 2000)
        original, = self.store.all()
        other_window = ReadingStore(self.path)
        other_window.update(original, self.first_day, 1200, 2300)

        with self.assertRaises(ReadingChangedError):
            self.store.update(original, self.first_day, 1100, 2100)
        with self.assertRaises(ReadingChangedError):
            self.store.delete(original)

        saved, = self.store.all()
        self.assertEqual((saved.cold, saved.hot), (1200, 2300))
        self.store.delete(saved)
        self.assertEqual(other_window.all(), [])


if __name__ == "__main__":
    unittest.main()
