# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import json
import os
import tempfile
import unittest

from src.core.app import projects


class ProjectsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = tmp.name

    def test_root_path(self):
        expected = os.path.join(os.path.expanduser("~"), "ucode", "ucode-desktop", "projects")
        self.assertEqual(projects.root(), expected)

    def test_create_project(self):
        out = projects.create("My App", self.base)
        entries = os.listdir(self.base)
        self.assertEqual(len(entries), 1)
        project_id = entries[0]
        folder = os.path.join(self.base, project_id)
        self.assertIn('Created project "My App"', out[0])
        self.assertIn("project id: " + project_id, "\n".join(out))
        with open(os.path.join(folder, ".ucode", "project.json"), encoding="utf-8") as file:
            data = json.load(file)
        self.assertEqual(data["id"], project_id)
        self.assertEqual(data["name"], "My App")

    def test_two_projects_get_different_ids(self):
        projects.create("One", self.base)
        projects.create("Two", self.base)
        self.assertEqual(len(os.listdir(self.base)), 2)

    def test_empty_name(self):
        self.assertIn("Usage", projects.create("  ", self.base)[0])


if __name__ == "__main__":
    unittest.main()
