"""Every skill and agent file starts with frontmatter that parses as YAML.

`claude plugin validate` does not catch a description with an unquoted ": " in it,
and a file whose frontmatter does not parse loads without its settings.
"""

import glob
import os
import unittest

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@unittest.skipUnless(yaml, "needs PyYAML")
class FrontmatterTests(unittest.TestCase):
    def test_every_skill_and_agent_has_a_name_and_a_description(self):
        paths = sorted(glob.glob(os.path.join(ROOT, "skills", "*", "SKILL.md"))
                       + glob.glob(os.path.join(ROOT, "agents", "*.md")))
        self.assertTrue(paths)
        for path in paths:
            with self.subTest(path=os.path.relpath(path, ROOT)):
                with open(path, encoding="utf-8") as handle:
                    parts = handle.read().split("---\n", 2)
                self.assertEqual(parts[0], "", "the file must start with ---")
                meta = yaml.safe_load(parts[1])
                self.assertTrue(meta.get("name"))
                self.assertTrue(meta.get("description"))


if __name__ == "__main__":
    unittest.main()
