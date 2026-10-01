"""Business-oriented understanding and domain semantics engine.

Analyzes database schemas and operational data to build a business-level model
of the organization (entities, relationships, processes, metrics, and contextual quick prompts).
"""

from __future__ import annotations

import re
from typing import Any
from pydantic import BaseModel, Field

from app.schema.models import DatabaseSchema, EntitySchema


class BusinessEntitySemantics(BaseModel):
    """Business-level meaning of a database entity (table/collection)."""

    table_name: str
    business_term: str
    description: str
    role: str = "operational"  # core | junction | dimension | transaction | lookup
    key_metrics: list[str] = Field(default_factory=list)


class BusinessContext(BaseModel):
    """Comprehensive business-oriented understanding of the connected organization."""

    domain: str
    domain_key: str  # workforce | ecommerce | saas | finance | healthcare | education | operations
    summary: str
    entities: list[BusinessEntitySemantics] = Field(default_factory=list)
    processes: list[str] = Field(default_factory=list)
    kpis: list[str] = Field(default_factory=list)
    quick_prompts: list[str] = Field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump()


def analyze_business_semantics(schema: DatabaseSchema) -> BusinessContext:
    """Analyze a database schema to infer its business domain, concepts, processes, and prompts."""
    table_names = [e.name.lower() for e in schema.entities]
    all_fields = [f.name.lower() for e in schema.entities for f in e.fields]

    # 1. Detect Business Domain
    domain, domain_key, summary = _detect_domain(table_names, all_fields, schema)

    # 2. Map Business Entities
    entities = [_map_entity_semantics(e, domain_key) for e in schema.entities]

    # 3. Infer Business Processes & Workflows
    processes = _infer_processes(domain_key, table_names)

    # 4. Infer Key Performance Indicators (KPIs)
    kpis = _infer_kpis(domain_key, table_names, all_fields)

    # 5. Generate Context-Aware Business Quick Prompts
    quick_prompts = _generate_business_prompts(domain_key, table_names, all_fields)

    return BusinessContext(
        domain=domain,
        domain_key=domain_key,
        summary=summary,
        entities=entities,
        processes=processes,
        kpis=kpis,
        quick_prompts=quick_prompts,
    )


def _detect_domain(
    table_names: list[str],
    field_names: list[str],
    schema: DatabaseSchema,
) -> tuple[str, str, str]:
    """Score matching domains using semantic keyword weights."""
    scores: dict[str, int] = {
        "workforce": 0,
        "ecommerce": 0,
        "saas": 0,
        "finance": 0,
        "healthcare": 0,
        "education": 0,
    }

    # Workforce / HR indicators
    hr_tables = {"employee", "employees", "department", "departments", "dept", "dept_emp", "dept_manager", "salaries", "salary", "titles", "title", "staff", "payroll", "attendance", "leave", "job"}
    hr_fields = {"emp_no", "dept_no", "hire_date", "birth_date", "salary", "from_date", "to_date", "job_id", "dept_name"}
    scores["workforce"] += sum(3 for t in table_names if t in hr_tables or any(k in t for k in ("emp", "dept", "salary", "title")))
    scores["workforce"] += sum(2 for f in field_names if f in hr_fields)

    # E-Commerce / Retail indicators
    ecom_tables = {"customer", "customers", "order", "orders", "order_item", "order_items", "product", "products", "item", "items", "cart", "payment", "payments", "shipping", "inventory", "category", "categories"}
    ecom_fields = {"customer_id", "order_id", "product_id", "quantity", "unit_price", "total_amount", "order_date", "sku"}
    scores["ecommerce"] += sum(3 for t in table_names if t in ecom_tables or any(k in t for k in ("order", "product", "cart", "payment")))
    scores["ecommerce"] += sum(2 for f in field_names if f in ecom_fields)

    # SaaS / Subscription indicators
    saas_tables = {"subscription", "subscriptions", "plan", "plans", "tier", "account", "accounts", "user", "users", "usage", "billing", "license", "tenant"}
    saas_fields = {"mrr", "plan_id", "renewal_date", "trial_ends_at", "quota", "usage_count"}
    scores["saas"] += sum(3 for t in table_names if t in saas_tables or any(k in t for k in ("subscrip", "plan", "tenant")))
    scores["saas"] += sum(2 for f in field_names if f in saas_fields)

    # Finance / Accounting indicators
    fin_tables = {"transaction", "transactions", "ledger", "transfer", "transfers", "expense", "expenses", "invoice", "invoices", "payout", "budget", "vendor"}
    fin_fields = {"amount", "balance", "debit", "credit", "currency", "due_date"}
    scores["finance"] += sum(3 for t in table_names if t in fin_tables or any(k in t for k in ("ledger", "transact", "expense", "invoice")))
    scores["finance"] += sum(2 for f in field_names if f in fin_fields)

    # Healthcare indicators
    health_tables = {"patient", "patients", "appointment", "appointments", "doctor", "doctors", "prescription", "prescriptions", "treatment"}
    scores["healthcare"] += sum(3 for t in table_names if t in health_tables)

    # Education indicators
    edu_tables = {"student", "students", "course", "courses", "enrollment", "enrollments", "instructor", "instructors", "grade"}
    scores["education"] += sum(3 for t in table_names if t in edu_tables)

    best_domain = max(scores, key=lambda k: scores[k])
    best_score = scores[best_domain]

    if best_score < 3:
        return (
            "General Business Operations",
            "operations",
            f"Operational database managing enterprise entities across {len(schema.entities)} primary data collections.",
        )

    domain_metadata = {
        "workforce": (
            "Human Resources & Workforce Management",
            "workforce",
            "Enterprise workforce system managing organizational hierarchy, employee records, departmental staffing, leadership, and compensation history.",
        ),
        "ecommerce": (
            "E-Commerce & Commercial Sales",
            "ecommerce",
            "Commercial sales platform managing customer accounts, order lifecycles, product catalogs, merchandising, and transactional revenue.",
        ),
        "saas": (
            "SaaS & Subscription Platform",
            "saas",
            "Subscription business platform tracking subscriber accounts, service tiers, recurring billing, utilization, and account health.",
        ),
        "finance": (
            "Financial & Accounting Operations",
            "finance",
            "Financial ledger and accounting system managing monetary transactions, accounts, cash flows, payables, and budget reconciliations.",
        ),
        "healthcare": (
            "Healthcare & Clinical Practice",
            "healthcare",
            "Clinical healthcare management system managing patient records, appointments, medical practitioners, and treatments.",
        ),
        "education": (
            "Education & Academic Administration",
            "education",
            "Academic administration system managing student records, course curriculums, faculty instruction, and enrollment cohorts.",
        ),
    }

    return domain_metadata.get(
        best_domain,
        (
            "General Business Operations",
            "operations",
            "Enterprise operations management system supporting company processes and records.",
        ),
    )


def _map_entity_semantics(entity: EntitySchema, domain_key: str) -> BusinessEntitySemantics:
    """Map physical table to a human business entity with descriptive purpose."""
    name_clean = entity.name.lower().replace("_", " ")

    # Pre-defined semantic dictionaries for common tables
    mappings = {
        "department": ("Business Units / Departments", "Organizational divisions managing functional teams and business initiatives", "core"),
        "departments": ("Business Units / Departments", "Organizational divisions managing functional teams and business initiatives", "core"),
        "employees": ("Staff / Team Members", "Workforce directory containing employee personal, career, and hiring details", "core"),
        "employee": ("Staff / Team Members", "Workforce directory containing employee personal, career, and hiring details", "core"),
        "dept_emp": ("Department Assignments", "Historical and active staffing allocations linking employees to business units", "junction"),
        "dept_manager": ("Department Leadership", "Management appointments and leadership oversight per department", "junction"),
        "salaries": ("Compensation Records", "Historical and active employee remuneration and payroll progressions", "transaction"),
        "salary": ("Compensation Records", "Historical and active employee remuneration and payroll progressions", "transaction"),
        "titles": ("Job Roles & Designations", "Professional job titles, career progression, and seniority designations", "dimension"),
        "title": ("Job Roles & Designations", "Professional job titles, career progression, and seniority designations", "dimension"),
        "customers": ("Clients / Customers", "Registered commercial accounts and individual purchasing clients", "core"),
        "customer": ("Clients / Customers", "Registered commercial accounts and individual purchasing clients", "core"),
        "orders": ("Customer Purchases / Orders", "Commercial transactions, purchase dates, order status, and total billing", "transaction"),
        "order": ("Customer Purchases / Orders", "Commercial transactions, purchase dates, order status, and total billing", "transaction"),
        "order_items": ("Order Line Items", "Individual products, quantities, and itemized billing per order", "junction"),
        "products": ("Product Catalog", "Available merchandise, service items, unit pricing, and inventory specifications", "core"),
        "product": ("Product Catalog", "Available merchandise, service items, unit pricing, and inventory specifications", "core"),
        "subscriptions": ("Customer Subscriptions", "Active recurring service plans, renewal periods, and subscriber statuses", "transaction"),
        "plans": ("Subscription Tiers", "Pricing tiers, service quotas, and feature allocations for subscribers", "dimension"),
    }

    if entity.name.lower() in mappings:
        term, desc, role = mappings[entity.name.lower()]
        return BusinessEntitySemantics(
            table_name=entity.name,
            business_term=term,
            description=desc,
            role=role,
            key_metrics=[f.name for f in entity.fields if not f.primary_key][:4],
        )

    # Heuristic fallback for custom entities
    term = name_clean.title()
    desc = f"Business records managing company {name_clean} data and related operations"
    role = "transaction" if any(f.name.lower() in ("amount", "total", "created_at", "date") for f in entity.fields) else "core"

    return BusinessEntitySemantics(
        table_name=entity.name,
        business_term=term,
        description=desc,
        role=role,
        key_metrics=[f.name for f in entity.fields if not f.primary_key][:4],
    )


def _infer_processes(domain_key: str, table_names: list[str]) -> list[str]:
    """Identify business processes supported by the available data."""
    if domain_key == "workforce":
        processes = [
            "Talent Acquisition & Employee Onboarding",
            "Department Staffing & Workforce Allocation",
            "Leadership Appointments & Department Management",
            "Compensation Reviews & Payroll Progression",
            "Career Progression & Professional Role Promotion",
        ]
    elif domain_key == "ecommerce":
        processes = [
            "Customer Acquisition & Relationship Management",
            "Order Processing, Billing & Fulfillment",
            "Product Catalog Management & Inventory Monitoring",
            "Customer Retention & Inactivity Re-engagement",
            "Commercial Revenue & Sales Performance Tracking",
        ]
    elif domain_key == "saas":
        processes = [
            "Subscriber Onboarding & Account Provisioning",
            "Subscription Lifecycle & Renewal Management",
            "Tier Upgrades & Feature Utilization",
            "Churn Risk Assessment & Customer Success Intervention",
        ]
    elif domain_key == "finance":
        processes = [
            "Monetary Transaction Processing & Reconciliation",
            "Departmental & Operational Expense Tracking",
            "Account Balancing & Cash Flow Monitoring",
            "Vendor Billing & Outflow Management",
        ]
    else:
        processes = [
            "Operational Record Tracking & Management",
            "Performance Monitoring & Status Verification",
            "Activity Trend Tracking & Anomaly Detection",
        ]

    return processes


def _infer_kpis(domain_key: str, table_names: list[str], field_names: list[str]) -> list[str]:
    """Identify key performance indicators (KPIs) relevant to the organization."""
    if domain_key == "workforce":
        return [
            "Total Workforce Headcount & Active Staff",
            "Fastest-Growing Departments (by recent hiring additions)",
            "Departmental Staffing Distribution & Capacity",
            "Total and Average Compensation across Units",
            "Management Coverage & Unassigned Operational Areas",
        ]
    elif domain_key == "ecommerce":
        return [
            "Monthly and Quarterly Sales Revenue",
            "Highest-Value Customers (by total purchase volume)",
            "Average Order Value (AOV) and Order Velocity",
            "Underperforming Products & Low-Volume Stock",
            "Customer Churn & Dormant Account Count",
        ]
    elif domain_key == "saas":
        return [
            "Monthly Recurring Revenue (MRR) & ARR",
            "Active Subscriber Count & Net Expansion",
            "Accounts at Risk of Churning",
            "Plan Distribution & Popular Subscription Tiers",
        ]
    elif domain_key == "finance":
        return [
            "Total Net Cash Flow and Balance Liquidity",
            "Top Operational Expense Categories",
            "Transaction Volume & Velocity Trends",
            "Pending Payables & Outstanding Invoices",
        ]
    else:
        return [
            "Overall Operational Volume & Activity",
            "Highest Activity Segments",
            "Recent Growth Trends & Velocity",
            "Areas Requiring Operational Attention",
        ]


def _generate_business_prompts(
    domain_key: str,
    table_names: list[str],
    field_names: list[str],
) -> list[str]:
    """Generate business-oriented, context-aware quick prompts tailored to this organization.

    CRITICAL RULE: NEVER generate technical prompts like 'Show all tables', 'Count rows',
    'Show database version', or 'Show schema'.
    """
    has_dept = any("dept" in t for t in table_names)
    has_emp = any("emp" in t for t in table_names)
    has_customer = any("customer" in t for t in table_names)
    has_order = any("order" in t or "sale" in t for t in table_names)
    has_product = any("product" in t or "item" in t for t in table_names)

    prompts: list[str] = []

    if domain_key == "workforce" or (has_dept and has_emp):
        prompts = [
            "Give me an overview of the organization and workforce.",
            "Which departments are growing the fastest?",
            "What are our key performance indicators?",
            "Which departments have the largest headcount and highest compensation?",
            "Which areas of the business need attention?",
            "Add a new department called Digital Marketing.",
        ]
    elif domain_key == "ecommerce" or (has_customer and has_order):
        prompts = [
            "How is the company performing this month?",
            "Who are our highest-value customers?",
            "Which products are underperforming?",
            "Find customers who haven't purchased recently.",
            "Give me a summary of this quarter’s sales.",
            "What are our key performance indicators?",
        ]
    elif domain_key == "saas":
        prompts = [
            "Give me an overview of our subscriber growth and revenue.",
            "What are our key performance indicators?",
            "Which accounts or subscriptions are at risk of churning?",
            "Which subscription plans are growing the fastest?",
            "Which areas of the business need attention?",
            "What changed recently in the business?",
        ]
    elif domain_key == "finance":
        prompts = [
            "Give me an overview of the company's financial performance.",
            "What are our key performance indicators?",
            "Which expense categories or accounts have grown the most?",
            "Are there any unusual trends or accounts needing review?",
            "What changed recently in the business?",
            "Which areas of the business need attention?",
        ]
    else:
        # Generic business prompts tailored with discovered entity names where applicable
        primary_entity = table_names[0].replace("_", " ").title() if table_names else "Business"
        prompts = [
            "Give me an overview of the business.",
            "What are our key performance indicators?",
            "Which areas of the business are performing best?",
            "What changed recently in the business?",
            "Which areas of the business need attention?",
            "Are there any unusual trends I should know about?",
        ]

    return prompts
