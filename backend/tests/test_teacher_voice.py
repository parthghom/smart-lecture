import unittest

import numpy as np

from app.services.speaker_embedding_service import classify_speaker_role


class TeacherVoiceRoleTests(unittest.TestCase):
    teacher = np.array([1.0, 0.0, 0.0], dtype=np.float32)

    def test_matching_voice_is_teacher(self):
        role, score = classify_speaker_role([0.99, 0.01, 0.0], self.teacher, 3.0)
        self.assertEqual(role, "Teacher")
        self.assertGreaterEqual(score, 0.78)

    def test_distant_voice_is_student(self):
        role, score = classify_speaker_role([0.0, 1.0, 0.0], self.teacher, 3.0)
        self.assertEqual(role, "Student")
        self.assertLessEqual(score, 0.60)

    def test_ambiguous_voice_is_unlabeled(self):
        role, _ = classify_speaker_role([0.7, 0.7, 0.0], self.teacher, 3.0)
        self.assertIsNone(role)

    def test_short_voice_is_unlabeled(self):
        role, score = classify_speaker_role([1.0, 0.0, 0.0], self.teacher, 2.49)
        self.assertIsNone(role)
        self.assertIsNone(score)

    def test_invalid_dimension_is_unlabeled(self):
        role, score = classify_speaker_role([1.0, 0.0], self.teacher, 4.0)
        self.assertIsNone(role)
        self.assertIsNone(score)


if __name__ == "__main__":
    unittest.main()
