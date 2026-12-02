from odoo.exceptions import AccessError
from odoo.tests.common import TransactionCase, tagged

from .common import MODULE


@tagged("post_install", "-at_install")
class TestInstall(TransactionCase):
    def test_module_is_installed(self):
        module = self.env["ir.module.module"].search([("name", "=", MODULE)])
        self.assertEqual(module.state, "installed")
        self.assertIn("edition.readiness.run", self.env)

    def test_only_base_is_required(self):
        module = self.env["ir.module.module"].search([("name", "=", MODULE)])
        self.assertEqual(module.dependencies_id.mapped("name"), ["base"])
        self.assertEqual(module.license, "LGPL-3")


@tagged("post_install", "-at_install")
class TestAccess(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        users = cls.env["res.users"]
        cls.internal = users.create(
            {
                "name": "Internal user",
                "login": "readiness_internal",
                "groups_id": [(6, 0, [cls.env.ref("base.group_user").id])],
            }
        )
        # The group "Access Rights" is implied by "Settings" but is not the same group.
        cls.manager = users.create(
            {
                "name": "Access rights manager",
                "login": "readiness_manager",
                "groups_id": [(6, 0, [cls.env.ref("base.group_erp_manager").id])],
            }
        )
        cls.admin = cls.env.ref("base.user_admin")

    def test_the_administrator_is_in_the_system_group(self):
        self.assertTrue(self.admin.has_group("base.group_system"))
        self.assertFalse(self.internal.has_group("base.group_system"))
        self.assertFalse(self.manager.has_group("base.group_system"))

    def test_other_users_cannot_read_create_or_scan(self):
        for user in (self.internal, self.manager):
            runs = self.env["edition.readiness.run"].with_user(user)
            with self.assertRaises(AccessError):
                runs.search([])
            with self.assertRaises(AccessError):
                runs.create({})
            run = self.env["edition.readiness.run"].create({})
            with self.assertRaises(AccessError):
                run.with_user(user).action_run_scan()
            with self.assertRaises(AccessError):
                run.with_user(user).read(["name"])

    def test_the_administrator_can_create_and_read(self):
        runs = self.env["edition.readiness.run"].with_user(self.admin)
        run = runs.create({})
        self.assertEqual(run.state, "draft")
        self.assertEqual(runs.search([("id", "=", run.id)]), run)

    def test_every_access_rule_is_for_the_system_group_only(self):
        rules = self.env["ir.model.access"].search(
            [("model_id.model", "=", "edition.readiness.run")]
        )
        self.assertTrue(rules)
        self.assertEqual(rules.mapped("group_id"), self.env.ref("base.group_system"))

    def test_the_menu_is_under_settings_and_hidden_from_other_users(self):
        menu = self.env.ref("%s.menu_edition_readiness_run" % MODULE)
        self.assertEqual(menu.parent_id, self.env.ref("base.menu_administration"))
        self.assertEqual(menu.groups_id, self.env.ref("base.group_system"))
        menus = self.env["ir.ui.menu"]
        self.assertIn(menu, menus.with_user(self.admin).search([("id", "=", menu.id)]))
        for user in (self.internal, self.manager):
            self.assertFalse(menus.with_user(user).search([("id", "=", menu.id)]))
