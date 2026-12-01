# Runs inside "odoo shell" (it provides "env"). Creates manual customizations through the
# real ORM, plus a few records to count. All content is made up and says SENTINEL.
import base64  # noqa: I001

PNG = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhWMjWQAA"
    "AABJRU5ErkJggg=="
)

asset = env["ir.model"].create(  # noqa: F821
    {
        "name": "Demo Asset",
        "model": "x_demo_asset",
        "field_id": [
            (0, 0, {"name": "x_studio_serial", "ttype": "char", "field_description": "Serial"})
        ],
    }
)


def manual_field(model, name):
    return env["ir.model.fields"].create(  # noqa: F821
        {
            "model_id": env["ir.model"]._get(model).id,  # noqa: F821
            "name": name,
            "ttype": "char",
            "field_description": name,
        }
    )


partner_field = manual_field("res.partner", "x_studio_tier")
tag_field = manual_field("project.tags", "x_studio_tag_note")
env["x_demo_asset"].create([{} for _ in range(7)])  # noqa: F821

partners = env["res.partner"].create(  # noqa: F821
    [{"name": "SENTINEL-PARTNER %d" % i} for i in range(30)]
)
partners[:12].write({"x_studio_tier": "SENTINEL-TIER"})
categories = env["res.partner.category"].create(  # noqa: F821
    [{"name": "SENTINEL-CATEGORY %d" % i} for i in range(2)]
)
partners[:9].write({"category_id": [(6, 0, categories.ids)]})
for partner in partners[:4]:
    partner.write({"image_1920": base64.b64encode(base64.b64decode(PNG))})

tags = env["project.tags"].create(  # noqa: F821
    [{"name": "SENTINEL-TAG %d" % i} for i in range(6)]
)
env["ir.attachment"].create(  # noqa: F821
    {
        "name": "SENTINEL-FILE.txt",
        "res_model": "project.tags",
        "res_id": tags[0].id,
        "raw": b"12345",
    }
)

View = env["ir.ui.view"]  # noqa: F821
partner_view = View.create(
    {
        "name": "Studio: partner customization",
        "model": "res.partner",
        "inherit_id": env.ref("base.view_partner_form").id,  # noqa: F821
        "arch": '<xpath expr="//sheet" position="inside"><field name="x_studio_tier"/></xpath>',
    }
)
tag_parent = View.search(
    [("model", "=", "project.tags"), ("inherit_id", "=", False)], order="id", limit=1
)
tag_view = View.create(
    {
        "name": "Studio: tag customization",
        "model": "project.tags",
        "inherit_id": tag_parent.id,
        "arch": '<xpath expr="//field[@name=\'name\']" position="after">'
        '<field name="x_studio_tag_note"/></xpath>',
    }
)

# What Studio does besides creating the records: register them under its own name.
records = [asset, partner_field, tag_field, partner_view, tag_view]
for number, record in enumerate(records):
    env["ir.model.data"].create(  # noqa: F821
        {
            "module": "studio_customization",
            "name": "sentinel_studio_%d" % number,
            "model": record._name,
            "res_id": record.id,
        }
    )
env.cr.commit()  # noqa: F821
print("TAG_PARENT_VIEW=%d" % tag_parent.id)
