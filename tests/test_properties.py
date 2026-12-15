import csv
import io
import random
import subprocess
import sys
import unittest
from rowitness import __version__
from rowitness.core import CSVSource, Runner, minimize


class FidelityProperties(unittest.TestCase):
    def test_seeded_roundtrips_and_subsets(self):
        rng = random.Random(72931)
        values = ["plain", "comma,value", 'a"quote', "multi\nline", "snow \u96ea", "", "carriage\rreturn"]
        for case in range(100):
            with self.subTest(case=case):
                delimiter = rng.choice([",", ";", "\t"])
                ending = rng.choice(["\n", "\r", "\r\n"])
                records = [["id", "value"]] + [[str(i), rng.choice(values)] for i in range(8)]
                encoded = []
                for record in records:
                    # Quote all fields so embedded CR/LF are valid under any terminator.
                    text = io.StringIO(newline="")
                    csv.writer(text, delimiter=delimiter, lineterminator=ending,
                               quoting=csv.QUOTE_ALL).writerow(record)
                    encoded.append(text.getvalue().encode())
                bom = rng.choice([b"", b"\xef\xbb\xbf"])
                raw = bom + b"".join(encoded)
                source = CSVSource(raw, delimiter)
                self.assertEqual(source.materialize(range(8)), raw)
                keep = sorted(rng.sample(range(8), rng.randrange(9)))
                candidate = source.materialize(keep)
                self.assertEqual(candidate, bom + encoded[0] + b"".join(encoded[i+1] for i in keep))
                parsed = list(csv.reader(io.StringIO(candidate.decode("utf-8-sig"), newline=""), delimiter=delimiter))
                self.assertEqual(parsed, [records[0]] + [records[i+1] for i in keep])

    def test_output_marker_across_chunk_boundary(self):
        code = "import sys;sys.stderr.write('x'*65534+'TARGET');sys.exit(42)"
        run = Runner([sys.executable, "-c", code, "{input}"], expect_exit=42,
                     stderr_contains="TARGET", repeats=1)
        self.assertTrue(run.check(b"h\n"))

    def test_version_matches_cli_and_manifest(self):
        result = subprocess.run([sys.executable, "-m", "rowitness", "--version"],
                                capture_output=True, text=True, check=True)
        self.assertEqual(result.stdout.strip(), f"rowitness {__version__}")
        run = Runner([sys.executable, "-c", "import sys;sys.exit(42)", "{input}"],
                     expect_exit=42, repeats=1)
        _, manifest = minimize(CSVSource(b"h\n"), run, 1)
        self.assertEqual(manifest["tool_version"], __version__)
