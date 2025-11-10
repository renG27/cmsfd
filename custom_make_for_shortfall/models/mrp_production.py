# custom_make_for_shortfall/models/mrp_production.py
from odoo import models, fields, api
import logging
_logger = logging.getLogger(__name__)

class MrpProduction(models.Model):
    _inherit = 'mrp.production'

    sale_order_id = fields.Many2one('sale.order', string='Source SO', readonly=True, copy=False, index=True)
    parent_mo_id = fields.Many2one('mrp.production', string='Parent MO', readonly=True, copy=False, index=True)
    child_mo_ids = fields.One2many('mrp.production', 'parent_mo_id', string='Child MOs')
    child_mo_count = fields.Integer(string="Child MO Count", compute='_compute_child_mo_count')
    job_order = fields.Char(string="Job Order")
    job_order_id = fields.Many2one('job.order', string="Job Order", copy=True, index=True)

    @api.depends('child_mo_ids')
    def _compute_child_mo_count(self):
        for mo in self:
            mo.child_mo_count = len(mo.child_mo_ids)

    def action_view_source_so(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'sale.order', 'res_id': self.sale_order_id.id, 'view_mode': 'form', 'target': 'current'}

    def action_view_parent_mo(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'mrp.production', 'res_id': self.parent_mo_id.id, 'view_mode': 'form', 'target': 'current'}

    def action_view_child_mos(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': 'Child MOs', 'res_model': 'mrp.production', 'view_mode': 'tree,form', 'domain': [('id', 'in', self.child_mo_ids.ids)], 'context': {'default_parent_mo_id': self.id}}

    def action_confirm(self):
        for mo in self:
            if mo.job_order and not mo.job_order_id:
                job_order_rec = self.env['job.order'].search([('name', '=', mo.job_order)], limit=1)
                if not job_order_rec:
                    job_order_rec = self.env['job.order'].create({'name': mo.job_order})
                mo.job_order_id = job_order_rec.id
        res = super(MrpProduction, self).action_confirm()
        for mo in self:
            mo._check_and_replenish_components()
        return res

    # In custom_make_for_shortfall/models/mrp_production.py

    def _check_and_replenish_components(self):
        self.ensure_one()
        buy_route = self.env.ref('purchase_stock.route_warehouse0_buy', raise_if_not_found=False)
        
        # 1. Initialize an empty list for the purchase lines
        pr_lines_to_create = []

        for move in self.move_raw_ids:
            product = move.product_id
            if product.type != 'product':
                continue
            
            available_qty = product.free_qty
            required_qty = move.product_uom_qty
            
            if required_qty > available_qty:
                shortfall_qty = required_qty - available_qty
                bom = self.env['mrp.bom']._bom_find(product, company_id=self.company_id.id, bom_type='normal')[product]
                
                if bom:
                    # This part remains the same: create child MOs immediately
                    child_mo = self.env['mrp.production'].create({
                        'product_id': product.id, 'product_uom_id': move.product_uom.id, 'product_qty': shortfall_qty,
                        'bom_id': bom.id, 'picking_type_id': bom.picking_type_id.id, 'origin': self.name,
                        'company_id': self.company_id.id, 'parent_mo_id': self.id,
                        'sale_order_id': self.sale_order_id.id,
                        'job_order_id': self.job_order_id.id,
                    })
                    child_mo.action_confirm()
                elif buy_route and buy_route in product.route_ids:
                    # 2. Instead of creating a PR, add its line details to our list
                    pr_lines_to_create.append((0, 0, {
                        'product_id': product.id,
                        'product_qty': shortfall_qty,
                        'product_uom_id': move.product_uom.id,
                        'name': product.display_name,
                    }))

        # 3. After checking all components, if there's anything in our list, create one PR
        if pr_lines_to_create:
            self.env['purchase.request'].sudo().create({
                'requested_by': self.env.user.id,
                'origin': self.name,
                'job_order_id': self.job_order_id.id,
                'description': f"Component requirement for MO {self.name}",
                'line_ids': pr_lines_to_create, # Pass the whole list here
            })
            
        return True