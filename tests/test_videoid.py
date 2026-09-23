import unittest

from gleaner.videoid import parse_video_id


class TestParseVideoId(unittest.TestCase):
    def test_variants(self):
        cases = {
            "https://www.youtube.com/watch?v=UF8uR6Z6KLc": "UF8uR6Z6KLc",
            "https://www.youtube.com/watch?v=UF8uR6Z6KLc&t=120s&list=WL": "UF8uR6Z6KLc",
            "https://youtu.be/UF8uR6Z6KLc": "UF8uR6Z6KLc",
            "https://youtu.be/UF8uR6Z6KLc?si=abc123": "UF8uR6Z6KLc",
            "https://www.youtube.com/shorts/aBcDeFgHiJk": "aBcDeFgHiJk",
            "https://www.youtube.com/live/aBcDeFgHiJk?feature=share": "aBcDeFgHiJk",
            "https://www.youtube.com/embed/aBcDeFgHiJk": "aBcDeFgHiJk",
            "https://m.youtube.com/watch?v=UF8uR6Z6KLc": "UF8uR6Z6KLc",
            "https://music.youtube.com/watch?v=UF8uR6Z6KLc": "UF8uR6Z6KLc",
            "youtube.com/watch?v=UF8uR6Z6KLc": "UF8uR6Z6KLc",
            "UF8uR6Z6KLc": "UF8uR6Z6KLc",
            # rich-text share blobs (iOS share sheet, chat messages)
            "Check this out! https://youtu.be/UF8uR6Z6KLc?si=AbC123 so good":
                "UF8uR6Z6KLc",
            "Steve Jobs talk - https://www.youtube.com/watch?si=x&v=UF8uR6Z6KLc&t=30s":
                "UF8uR6Z6KLc",
            "Title\nhttps://www.youtube.com/shorts/aBcDeFgHiJk\nshared via app":
                "aBcDeFgHiJk",
        }
        for url, vid in cases.items():
            self.assertEqual(parse_video_id(url), vid, url)

    def test_rejects(self):
        for bad in ["", "https://example.com/watch?v=UF8uR6Z6KLc",
                    "https://www.youtube.com/", "notavideo", "https://youtu.be/short"]:
            with self.assertRaises(ValueError, msg=bad):
                parse_video_id(bad)


if __name__ == "__main__":
    unittest.main()
