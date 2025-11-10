from odoo import models, fields, api

class StockPicking(models.Model):
    _inherit = 'stock.picking'

    job_order_id = fields.Many2one(
        'job.order',
        string="Job Order",
        compute='_compute_job_order_id',
        store=True,
    )

    @api.depends('origin')
    def _compute_job_order_id(self):
        for picking in self:
            picking.job_order_id = False
            if picking.origin:
                mo = self.env['mrp.production'].search(
                    [('name', '=', picking.origin)], limit=1
                )
                if mo and mo.job_order_id:
                    picking.job_order_id = mo.job_order_id
                else:
                    so = self.env['sale.order'].search(
                        [('name', '=', picking.origin)], limit=1
                    )
                    if so and so.job_order_id:
                        picking.job_order_id = so.job_order_id