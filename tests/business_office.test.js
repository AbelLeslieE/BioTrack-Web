const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");

const root = path.resolve(__dirname, "..");
const read = relative => fs.readFileSync(path.join(root, relative), "utf8");

test("Business Office stays separate from patient billing", () => {
    const model = read("backend/models/business.py");
    const view = read("frontend/dashboard_v2/views/businessView.js");
    assert.match(model, /institutional finance/i);
    assert.match(view, /No patient billing data/);
    assert.doesNotMatch(model, /patient_(?:id|name)|invoice_to_patient/i);
});

test("business portal covers budgets purchases payments insurers and reports", () => {
    const view = read("frontend/dashboard_v2/views/businessView.js");
    const route = read("backend/routes/business_routes.py");
    for (const phrase of ["Budget execution", "Complete purchase workflow", "Payment and receipt ledger", "Insurance schemes and settlements", "Download CSV"]) {
        assert.match(view, new RegExp(phrase));
    }
    assert.match(route, /committed_spend/);
    assert.match(route, /insurance_outstanding/);
    assert.match(route, /source_type="purchase"/);
    assert.match(route, /source_type="insurance_claim"/);
});

test("administrator dashboard exposes financial supervision", () => {
    const dashboard = read("frontend/dashboard_v2/views/dashboardView.js");
    const dashboardData = read("frontend/dashboard_v2/js/dashboard.js");
    assert.match(dashboard, /Hospital financial position/);
    assert.match(dashboard, /Purchases to approve/);
    assert.match(dashboardData, /\/api\/business\/admin-summary/);
    assert.match(dashboardData, /recent_pending/);
});

test("supplier workflow covers vendors quotations invoices partial payments and documents", () => {
    const model = read("backend/models/business.py");
    const route = read("backend/routes/business_routes.py");
    const view = read("frontend/dashboard_v2/views/businessView.js");
    for (const name of ["BusinessVendor", "SupplierQuotation", "SupplierInvoice", "SupplierPayment", "BusinessDocument"]) assert.match(model, new RegExp(`class ${name}`));
    for (const phrase of ["Quotation value comparison", "Vendor master", "Supplier invoices", "Payment approval queue", "Outstanding report", "Supporting documents"]) assert.match(view, new RegExp(phrase));
    assert.match(route, /vendor-outstanding\.csv/);
    assert.match(route, /Pending Approval/);
    assert.match(route, /source_type="supplier_payment"/);
    assert.match(model, /Numeric\(18, 2\)/);
});

test("quotation comparison recommends best overall value with adjustable priorities", () => {
    const route = read("backend/routes/business_routes.py");
    const view = read("frontend/dashboard_v2/views/businessView.js");
    for (const criterion of ["price", "warranty", "delivery", "payment_terms"]) assert.match(route, new RegExp(`"${criterion}"`));
    for (const phrase of ["Best overall value", "stronger overall", "Evaluation priorities", "Decision support, not automatic approval", "evaluateBusinessQuotations"]) assert.match(view, new RegExp(phrase));
    assert.match(view, /businessQuoteDefaultWeights/);
    assert.match(view, /dominatesCount/);
});

test("quotations have a dedicated Business Office module", () => {
    const view = read("frontend/dashboard_v2/views/businessView.js");
    assert.match(view, /businessTabButton\("quotations", "scale", "Quotations"\)/);
    assert.match(view, /quotations: renderBusinessQuotations/);
    assert.match(view, /function renderBusinessQuotations\(\)/);
    for (const phrase of ["Quotation register", "Quotation overview", "Ready to compare", "One decision route"]) assert.match(view, new RegExp(phrase));
    assert.match(view, /openPurchaseWorkflow\(\$\{item\.id\}\)/);
    assert.match(view, /Read-only hospital-wide record/);
});

test("quotation selection is locked inside the purchase workflow", () => {
    const route = read("backend/routes/business_routes.py");
    const view = read("frontend/dashboard_v2/views/businessView.js");
    assert.match(route, /supplier decision is locked for audit/);
    assert.match(route, /Quotation collection is locked/);
    for (const phrase of ["Complete purchase workflow", "Open workflow", "Supplier decision locked", "All other quotations remain visible", "Selection locked"]) assert.match(view, new RegExp(phrase));
    assert.match(view, /function openPurchaseWorkflow\(purchaseId\)/);
    assert.match(view, /openQuotationComparison\(\$\{purchase\.id\}, true\)/);
});

test("quotation numbers are assigned automatically", () => {
    const schema = read("backend/schemas/business_schema.py");
    const route = read("backend/routes/business_routes.py");
    const view = read("frontend/dashboard_v2/views/businessView.js");
    assert.match(schema, /quote_number: str = Field\(default=""/);
    assert.match(route, /row\.quote_number = f"QT-\{data\.quote_date\.year\}-\{row\.id:03d\}"/);
    assert.match(view, /Assigned automatically when saved/);
    assert.doesNotMatch(view, /businessField\("Quotation number \*"/);
});

test("vendor numbers are assigned automatically", () => {
    const schema = read("backend/schemas/business_schema.py");
    const route = read("backend/routes/business_routes.py");
    const view = read("frontend/dashboard_v2/views/businessView.js");
    assert.doesNotMatch(schema, /class VendorInput[\s\S]*?vendor_code:/);
    assert.match(route, /row\.vendor_code = f"VEN-\{row\.id:03d\}"/);
    assert.match(view, /Assigned automatically when saved/);
    assert.doesNotMatch(view, /businessField\("Vendor code \*"/);
});

test("quotations can be edited with complete commercial details", () => {
    const model = read("backend/models/business.py");
    const route = read("backend/routes/business_routes.py");
    const migration = read("backend/migrations/add_quotation_details.py");
    const view = read("frontend/dashboard_v2/views/businessView.js");
    for (const field of ["installation_amount", "training_details", "tax_rate", "amc_annual_amount", "amc_terms", "additional_conditions"]) {
        assert.match(model, new RegExp(field));
        assert.match(migration, new RegExp(field));
    }
    assert.match(route, /@router\.put\("\/quotations\/\{quotation_id\}"\)/);
    assert.match(view, /quotationUpdate: \{ title: "Edit supplier quotation"/);
    assert.match(view, /function openQuotationDetails\(quotationId\)/);
    for (const phrase of ["Quotation breakdown", "Vendor details", "Additional conditions", "Edit quotation"]) assert.match(view, new RegExp(phrase));
});

test("business summary keeps long currency values readable", () => {
    const view = read("frontend/dashboard_v2/views/businessView.js");
    const css = read("frontend/dashboard_v2/css/business.css");
    assert.match(view, /amount\.length > 18 \? "is-very-long"/);
    assert.match(view, /title="\$\{businessEscape\(amount\)\}"/);
    assert.match(css, /business-summary-card>div\{min-width:0;flex:1\}/);
    assert.match(css, /business-summary-card strong\.is-long/);
    assert.match(css, /@media\(max-width:480px\)\{\.business-summary-grid\{grid-template-columns:1fr\}/);
});

test("native accounting and GST are exposed inside the BioTrack Business Office", () => {
    const view = read("frontend/dashboard_v2/views/businessView.js");
    const route = read("backend/routes/accounting_routes.py");
    const service = read("backend/services/accounting_service.py");
    const migration = read("backend/migrations/add_native_accounting.py");
    const businessRoute = read("backend/routes/business_routes.py");
    const posting = read("backend/services/accounting_posting_service.py");
    assert.match(view, /businessTabButton\("accounting", "book-open-check", "Accounting & GST"\)/);
    assert.match(view, /\/api\/finance\/dashboard/);
    assert.match(view, /function openGSTCalculator\(\)/);
    assert.match(view, /function openJournalEntry\(\)/);
    assert.match(view, /function openTrialBalance\(companyId\)/);
    assert.match(view, /function openFinancialStatements\(companyId\)/);
    assert.match(view, /function openGeneralLedger\(companyId\)/);
    assert.match(route, /@router\.post\("\/gst\/calculate"\)/);
    assert.match(route, /@router\.post\("\/journals"\)/);
    assert.match(route, /@router\.get\("\/trial-balance\/\{company_id\}"\)/);
    assert.match(route, /@router\.get\("\/financial-statements\/\{company_id\}"\)/);
    assert.match(route, /@router\.get\("\/general-ledger\/\{company_id\}"\)/);
    assert.match(service, /ROUND_HALF_UP/);
    assert.match(service, /Journal entry is not balanced/);
    assert.match(businessRoute, /post_approved_supplier_invoice/);
    assert.match(businessRoute, /post_completed_supplier_payment/);
    assert.match(posting, /source_type="supplier_invoice"/);
    assert.match(posting, /source_type="supplier_payment"/);
    for (const table of ["finance_companies", "finance_accounts", "finance_journal_entries", "finance_journal_lines"]) assert.match(migration, new RegExp(table));
});

test("procurement uses the correct automatic accounting boundary", () => {
    const view = read("frontend/dashboard_v2/views/businessView.js");
    const route = read("backend/routes/accounting_routes.py");
    const posting = read("backend/services/accounting_posting_service.py");
    for (const phrase of ["Purchasing → accounting and GST", "PO commitments", "Correct invoice-based accounting", "Updates automatically", "No ledger entry"]) assert.match(view, new RegExp(phrase));
    assert.match(route, /procurement_integration/);
    assert.match(route, /Purchase orders are commitments and goods receipts are matching evidence/);
    assert.match(route, /@router\.post\("\/procurement-postings\/sync"/);
    assert.match(posting, /def sync_business_office_postings/);
    assert.match(posting, /source_type="supplier_invoice"/);
    assert.match(posting, /source_type="supplier_payment"/);
});

test("native banking imports and reconciles statement transactions", () => {
    const view = read("frontend/dashboard_v2/views/businessView.js");
    const route = read("backend/routes/accounting_routes.py");
    const model = read("backend/models/accounting.py");
    assert.match(view, /businessTabButton\("banking", "landmark", "Banking"\)/);
    for (const name of ["FinanceBankAccount", "FinanceBankTransaction"]) assert.match(model, new RegExp(`class ${name}`));
    assert.match(route, /@router\.post\("\/bank-transactions\/import"\)/);
    assert.match(route, /@router\.get\("\/bank-transactions\/\{transaction_id\}\/suggestions"\)/);
    assert.match(route, /@router\.patch\("\/bank-transactions\/\{transaction_id\}\/reconcile"/);
    for (const name of ["openBankAccountForm", "openBankImportForm", "openBankReconciliation", "reconcileBankTransaction"]) assert.match(view, new RegExp(`function ${name}`));
});

test("accounting governance supports immutable reversals and forward-only period locks", () => {
    const view = read("frontend/dashboard_v2/views/businessView.js");
    const route = read("backend/routes/accounting_routes.py");
    assert.match(route, /@router\.post\("\/journals\/\{journal_id\}\/reverse"/);
    assert.match(route, /@router\.patch\("\/companies\/\{company_id\}\/lock-date"/);
    assert.match(route, /original\.status = "Reversed"/);
    assert.match(route, /period lock can only move forward/i);
    assert.match(view, /function openJournalReversal/);
    assert.match(view, /function openPeriodLockForm/);
});

test("payable and institutional receivable aging excludes patient billing", () => {
    const view = read("frontend/dashboard_v2/views/businessView.js");
    const route = read("backend/routes/accounting_routes.py");
    assert.match(route, /@router\.get\("\/aging"\)/);
    for (const bucket of ["Current", "1-30", "31-60", "61-90", "90+"]) assert.match(route, new RegExp(bucket.replace("+", "\\+")));
    assert.match(view, /function openAgingReport/);
    assert.match(view, /AP \/ AR aging/);
    assert.match(route, /aggregate institutional payer claims only; no patient billing data/i);
});

test("fixed asset accounting links BioTrack equipment to depreciation journals", () => {
    const view = read("frontend/dashboard_v2/views/businessView.js");
    const route = read("backend/routes/asset_accounting_routes.py");
    const model = read("backend/models/accounting.py");
    assert.match(view, /businessTabButton\("fixedAssets", "monitor-cog", "Fixed assets"\)/);
    for (const name of ["FinanceAssetCategory", "FinanceAssetRecord", "FinanceDepreciationSchedule"]) assert.match(model, new RegExp(`class ${name}`));
    assert.match(route, /@router\.post\("\/capitalize"/);
    assert.match(route, /@router\.post\("\/depreciation\/\{schedule_id\}\/post"/);
    assert.match(route, /source_type="asset_depreciation"/);
    assert.match(view, /function openAssetCapitalizationForm/);
    assert.match(view, /function postAssetDepreciation/);
});

test("fixed asset lifecycle supports impairment revaluation transfer and disposal", () => {
    const view = read("frontend/dashboard_v2/views/businessView.js");
    const route = read("backend/routes/asset_accounting_routes.py");
    const model = read("backend/models/accounting.py");
    assert.match(model, /class FinanceAssetEvent/);
    for (const endpoint of ["impair", "revalue", "transfer", "dispose"]) {
        assert.match(route, new RegExp(`@router\\.post\\(\"/\\{asset_id\\}/${endpoint}\"`));
    }
    for (const source of ["asset_impairment", "asset_revaluation", "asset_disposal"]) assert.match(route, new RegExp(`source_type=\"${source}\"`));
    assert.match(view, /function openAssetLifecycleForm/);
    assert.match(view, /function submitAssetLifecycle/);
    assert.match(view, /Lifecycle event history/);
});

test("business module exposes complete setup and document workflows", () => {
    const view = read("frontend/dashboard_v2/views/businessView.js");
    const route = read("backend/routes/business_routes.py");
    assert.match(view, /Manages hospital budgets, purchases, suppliers, accounting, assets and insurance/);
    for (const name of ["openFinanceAccountForm", "openFinanceCostCenterForm", "openFinanceTaxTemplateForm", "submitFinanceMaster"]) {
        assert.match(view, new RegExp(`function ${name}`));
    }
    assert.match(view, /debit_cost_center_id/);
    assert.match(view, /budgetUpdate/);
    for (const recordType of ["budget", "purchase", "transaction", "policy", "claim"]) {
        assert.match(route, new RegExp(`"${recordType}":`));
        assert.match(view, new RegExp(`openBusinessDocuments\\('${recordType}'`));
    }
});

test("procure-to-pay controls cover contracts forecasting alerts GST and TDS", () => {
    const model = read("backend/models/business.py");
    const route = read("backend/routes/business_routes.py");
    const migration = read("backend/migrations/add_business_controls.py");
    const view = read("frontend/dashboard_v2/views/businessView.js");
    const css = read("frontend/dashboard_v2/css/business.css");
    for (const name of ["PurchaseOrder", "GoodsReceipt", "BusinessContract", "SupplierTaxReconciliation"]) assert.match(model, new RegExp(`class ${name}`));
    for (const endpoint of ["/purchase-orders", "/goods-receipts", "/contracts", "/invoices/{invoice_id}/match", "/invoices/{invoice_id}/tax-reconciliation"]) assert.match(route, new RegExp(endpoint.replace(/[{}]/g, "\\$&")));
    for (const phrase of ["Controls & forecasts", "Live alerts", "Expected cash movements", "Purchase orders and goods receipts", "Supplier contracts and AMCs", "Invoice, GST and TDS control"]) assert.match(view, new RegExp(phrase));
    assert.match(route, /Next 30 days/);
    assert.match(route, /Days 31–60/);
    assert.match(route, /Days 61–90/);
    assert.match(route, /Unreconciled bank transaction/);
    assert.match(route, /Large purchase/);
    assert.match(view, /function refreshBusinessInvoiceMatch/);
    assert.match(css, /business-control-kpis/);
    assert.match(migration, /net_payable_amount/);
    const notifications = read("backend/routes/dashboard_routes.py");
    assert.match(notifications, /business_dashboard\(None, db\)/);
    assert.match(notifications, /"businessPortal"/);
});

test("rejected invoice correction opens a populated form and resubmits the same record", async () => {
    const vm = require("node:vm");
    const view = read("frontend/dashboard_v2/views/businessView.js");
    const invoice = {
        id: 11, purchase_id: 22, vendor_id: 33, vendor_name: "Vendor", request_number: "PR-1",
        invoice_number: "INV-1", stored_status: "Rejected", approval_note: "Correct tax <review>",
        invoice_date: "2026-12-03", due_date: "2027-01-03", subtotal_amount: "800.00",
        tax_amount: "100.00", discount_amount: "0.00", tds_rate: "2.00",
    };
    const modal = { innerHTML: "", querySelector: () => null };
    const errorBox = { hidden: true };
    const requests = [];
    const notifications = [];
    const context = vm.createContext({
        document: { getElementById: id => id === "businessModal" ? modal : errorBox },
        localStorage: { getItem: () => null },
        window: { BioTrackToast: { success: title => notifications.push(title) } },
        FormData: class { constructor(form) { this.values = form.values; } entries() { return this.values; } },
        fetch: async (url, options) => {
            requests.push([url, options]);
            return { ok: true, json: async () => ({ id: 11, stored_status: "Submitted" }) };
        },
        invoice,
    });
    vm.runInContext(view, context);
    vm.runInContext('businessData = {invoices: [invoice]}; loadBusinessPortal = async () => {};', context);
    assert.match(vm.runInContext('businessInvoiceActions(invoice, false)', context), /Correct &amp; resubmit/);
    assert.doesNotMatch(vm.runInContext('businessInvoiceActions({...invoice, stored_status: "Approved"}, false)', context), /invoiceResubmit/);
    vm.runInContext('openBusinessForm("invoiceResubmit", 11)', context);
    assert.match(modal.innerHTML, /name="invoice_number" type="text" value="INV-1"[^>]*readonly/);
    assert.match(modal.innerHTML, /name="subtotal_amount" type="number" value="800.00"/);
    assert.match(modal.innerHTML, /Correct tax &lt;review&gt;/);
    assert.match(modal.innerHTML, /Resubmit for approval/);

    context.event = {
        preventDefault() {},
        currentTarget: {
            dataset: { kind: "invoiceResubmit", recordId: "11" },
            querySelector: () => ({ disabled: false }),
            values: Object.entries({ purchase_id: "22", vendor_id: "33", quotation_id: "", purchase_order_id: "", goods_receipt_id: "", invoice_number: "INV-1", subtotal_amount: "720.00", tax_amount: "80.00" }),
        },
    };
    await vm.runInContext("submitBusinessForm(event)", context);
    assert.equal(requests[0][0], "/api/business/invoices/11/resubmit");
    assert.equal(requests[0][1].method, "PUT");
    const payload = JSON.parse(requests[0][1].body);
    assert.equal(payload.invoice_number, "INV-1");
    assert.equal(payload.vendor_id, 33);
    assert.equal(payload.goods_receipt_id, null);
    assert.equal(payload.tax_amount, "80.00");
    assert.deepEqual(notifications, ["Invoice resubmitted"]);
    assert.equal(modal.innerHTML, "");
});
