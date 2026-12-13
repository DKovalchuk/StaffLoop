"""UI-only demo content for the workspace experience.

Nothing in this module is persisted or used by a use case. Every card rendered from it
carries a visible "demo" marker and every action is either a safe local link or disabled.
Names, handles and figures are synthetic; e-mail domains use ``.invalid``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from staffloop.application.ports.identity import AccessProfile


@dataclass(frozen=True, slots=True)
class MockPerson:
    slug: str
    name: str
    role_code: str
    title_key: str
    unit_key: str
    email: str
    phone: str
    telegram: str
    matrix: str
    city: str
    manager_slug: str | None
    start_date: date
    birthday: date
    skills: tuple[str, ...]
    bio_key: str
    status_key: str
    status_tone: str
    salary_band: str
    salary: Decimal
    bonus_pct: int
    review_rating: Decimal
    next_review: date
    projects: tuple[str, ...]


PEOPLE: tuple[MockPerson, ...] = (
    MockPerson(
        "andrei-rusu",
        "Andrei Rusu",
        "director",
        "mock.title.director",
        "mock.unit.leadership",
        "andrei.rusu@example.invalid",
        "+373 22 000 101",
        "@andrei_rusu",
        "@andrei:staffloop.md",
        "Chișinău",
        None,
        date(2021, 3, 1),
        date(1978, 3, 18),
        ("Strategy", "Governance", "M&A"),
        "mock.bio.andrei",
        "mock.status.office",
        "success",
        "E1",
        Decimal("42000"),
        20,
        Decimal("4.8"),
        date(2027, 2, 15),
        ("Nordis", "Atlas"),
    ),
    MockPerson(
        "dmitri-ceban",
        "Dmitri Ceban",
        "manager",
        "mock.title.manager",
        "mock.unit.delivery",
        "dmitri.ceban@example.invalid",
        "+373 22 000 104",
        "@dmitri_ceban",
        "@dmitri:staffloop.md",
        "Chișinău",
        "andrei-rusu",
        date(2022, 8, 15),
        date(1986, 11, 2),
        ("Delivery", "Coaching", "Coverage"),
        "mock.bio.dmitri",
        "mock.status.remote",
        "info",
        "D1",
        Decimal("28500"),
        12,
        Decimal("4.5"),
        date(2027, 1, 20),
        ("Nordis", "Kestrel"),
    ),
    MockPerson(
        "cristina-borta",
        "Cristina Borta",
        "employee",
        "mock.title.hr_admin",
        "mock.unit.people",
        "cristina.borta@example.invalid",
        "+373 22 000 103",
        "@cristina_borta",
        "@cristina:staffloop.md",
        "Chișinău",
        "andrei-rusu",
        date(2023, 2, 1),
        date(1995, 5, 19),
        ("HR operations", "Recruiting", "Labor law"),
        "mock.bio.cristina",
        "mock.status.office",
        "success",
        "B2",
        Decimal("19500"),
        10,
        Decimal("4.6"),
        date(2027, 3, 10),
        ("People hub", "Onboarding 2.0"),
    ),
    MockPerson(
        "ana-munteanu",
        "Ana Munteanu",
        "employee",
        "mock.title.client_coordinator",
        "mock.unit.delivery",
        "ana.munteanu@example.invalid",
        "+373 22 000 105",
        "@ana_munteanu",
        "@ana:staffloop.md",
        "Bălți",
        "dmitri-ceban",
        date(2023, 6, 12),
        date(1990, 9, 30),
        ("Client care", "Escalations", "Romanian"),
        "mock.bio.ana",
        "mock.status.leave",
        "warning",
        "B1",
        Decimal("17500"),
        8,
        Decimal("4.2"),
        date(2026, 12, 5),
        ("Nordis", "Client desk"),
    ),
    MockPerson(
        "ion-ciobanu",
        "Ion Ciobanu",
        "employee",
        "mock.title.document_specialist",
        "mock.unit.delivery",
        "ion.ciobanu@example.invalid",
        "+373 22 000 106",
        "@ion_ciobanu",
        "@ion:staffloop.md",
        "Chișinău",
        "dmitri-ceban",
        date(2024, 1, 9),
        date(1996, 1, 27),
        ("Document control", "Archiving", "SOP"),
        "mock.bio.ion",
        "mock.status.office",
        "success",
        "B1",
        Decimal("16500"),
        8,
        Decimal("4.0"),
        date(2026, 12, 12),
        ("Kestrel", "Records"),
    ),
    MockPerson(
        "tatiana-lupu",
        "Tatiana Lupu",
        "employee",
        "mock.title.document_specialist",
        "mock.unit.delivery",
        "tatiana.lupu@example.invalid",
        "+373 22 000 107",
        "@tatiana_lupu",
        "@tatiana:staffloop.md",
        "Chișinău",
        "dmitri-ceban",
        date(2024, 5, 20),
        date(1993, 6, 11),
        ("Document control", "Quality", "Training"),
        "mock.bio.tatiana",
        "mock.status.remote",
        "info",
        "B1",
        Decimal("16500"),
        8,
        Decimal("4.3"),
        date(2026, 11, 28),
        ("Kestrel", "Quality pass"),
    ),
    MockPerson(
        "sergiu-rotaru",
        "Sergiu Rotaru",
        "employee",
        "mock.title.document_specialist",
        "mock.unit.delivery",
        "sergiu.rotaru@example.invalid",
        "+373 22 000 108",
        "@sergiu_rotaru",
        "@sergiu:staffloop.md",
        "Chișinău",
        "dmitri-ceban",
        date(2024, 9, 2),
        date(1998, 4, 5),
        ("Document control", "Client files", "Excel"),
        "mock.bio.sergiu",
        "mock.status.office",
        "success",
        "B1",
        Decimal("16500"),
        8,
        Decimal("4.0"),
        date(2027, 1, 15),
        ("Records", "Kestrel"),
    ),
    MockPerson(
        "natalia-cojocaru",
        "Natalia Cojocaru",
        "employee",
        "mock.title.document_specialist",
        "mock.unit.delivery",
        "natalia.cojocaru@example.invalid",
        "+373 22 000 109",
        "@natalia_cojocaru",
        "@natalia:staffloop.md",
        "Chișinău",
        "dmitri-ceban",
        date(2023, 10, 3),
        date(1994, 12, 12),
        ("Document control", "Compliance", "Mentoring"),
        "mock.bio.natalia",
        "mock.status.office",
        "success",
        "B1",
        Decimal("17000"),
        8,
        Decimal("4.4"),
        date(2027, 2, 2),
        ("Records", "Quality pass"),
    ),
    MockPerson(
        "pavel-moraru",
        "Pavel Moraru",
        "employee",
        "mock.title.document_specialist",
        "mock.unit.delivery",
        "pavel.moraru@example.invalid",
        "+373 22 000 110",
        "@pavel_moraru",
        "@pavel:staffloop.md",
        "Orhei",
        "dmitri-ceban",
        date(2022, 4, 18),
        date(1991, 8, 24),
        ("Document control", "Reporting", "Automation"),
        "mock.bio.pavel",
        "mock.status.office",
        "success",
        "B2",
        Decimal("18000"),
        9,
        Decimal("4.1"),
        date(2026, 12, 20),
        ("Kestrel", "Automation"),
    ),
    MockPerson(
        "victor-spinei",
        "Victor Spinei",
        "manager",
        "mock.title.finance_manager",
        "mock.unit.finance",
        "victor.spinei@example.invalid",
        "+373 22 000 111",
        "@victor_spinei",
        "@victor:staffloop.md",
        "Chișinău",
        "andrei-rusu",
        date(2020, 11, 2),
        date(1979, 10, 3),
        ("Finance", "Payroll", "Controls"),
        "mock.bio.victor",
        "mock.status.office",
        "success",
        "D1",
        Decimal("31000"),
        15,
        Decimal("4.7"),
        date(2027, 1, 30),
        ("Atlas", "Payroll control"),
    ),
    MockPerson(
        "olga-bejan",
        "Olga Bejan",
        "accountant",
        "mock.title.accountant",
        "mock.unit.finance",
        "olga.bejan@example.invalid",
        "+373 22 000 112",
        "@olga_bejan",
        "@olga:staffloop.md",
        "Chișinău",
        "victor-spinei",
        date(2022, 3, 14),
        date(1987, 3, 21),
        ("Payroll", "Statutory reports", "Excel"),
        "mock.bio.olga",
        "mock.status.remote",
        "info",
        "B2",
        Decimal("21000"),
        10,
        Decimal("4.6"),
        date(2027, 2, 8),
        ("Atlas", "Pontaj"),
    ),
    MockPerson(
        "irina-cazacu",
        "Irina Cazacu",
        "employee",
        "mock.title.office_manager",
        "mock.unit.office",
        "irina.cazacu@example.invalid",
        "+373 22 000 113",
        "@irina_cazacu",
        "@irina:staffloop.md",
        "Chișinău",
        "andrei-rusu",
        date(2024, 2, 5),
        date(1999, 7, 17),
        ("Office", "Events", "Travel"),
        "mock.bio.irina",
        "mock.status.office",
        "success",
        "B1",
        Decimal("15000"),
        7,
        Decimal("4.3"),
        date(2026, 12, 18),
        ("Office move", "Townhall"),
    ),
    MockPerson(
        "elena-popescu",
        "Elena Popescu",
        "owner",
        "mock.title.owner",
        "mock.unit.leadership",
        "elena.popescu@example.invalid",
        "+373 22 000 114",
        "@elena_popescu",
        "@elena:staffloop.md",
        "Chișinău",
        None,
        date(2020, 1, 15),
        date(1975, 3, 14),
        ("Governance", "Investment", "Board"),
        "mock.bio.elena",
        "mock.status.office",
        "success",
        "E2",
        Decimal("0"),
        0,
        Decimal("4.9"),
        date(2027, 4, 1),
        ("Board", "Atlas"),
    ),
)


@dataclass(frozen=True, slots=True)
class MockEvent:
    slug: str
    title_key: str
    date: date
    time: str
    place_key: str
    kind: str
    description_key: str
    attendees: int


EVENTS: tuple[MockEvent, ...] = (
    MockEvent(
        "townhall",
        "mock.event.townhall.title",
        date(2026, 6, 18),
        "10:00",
        "mock.event.townhall.place",
        "company",
        "mock.event.townhall.desc",
        64,
    ),
    MockEvent(
        "product-demo",
        "mock.event.demo.title",
        date(2026, 6, 23),
        "15:00",
        "mock.event.demo.place",
        "product",
        "mock.event.demo.desc",
        28,
    ),
    MockEvent(
        "wellbeing",
        "mock.event.wellbeing.title",
        date(2026, 6, 26),
        "17:30",
        "mock.event.wellbeing.place",
        "people",
        "mock.event.wellbeing.desc",
        21,
    ),
    MockEvent(
        "payroll-cutoff",
        "mock.event.payroll.title",
        date(2026, 7, 2),
        "09:00",
        "mock.event.payroll.place",
        "finance",
        "mock.event.payroll.desc",
        9,
    ),
    MockEvent(
        "summer-offsite",
        "mock.event.offsite.title",
        date(2026, 7, 10),
        "09:00",
        "mock.event.offsite.place",
        "company",
        "mock.event.offsite.desc",
        52,
    ),
)

ANNOUNCEMENTS: tuple[dict[str, str], ...] = (
    {
        "title_key": "mock.announcement.benefits.title",
        "body_key": "mock.announcement.benefits.body",
        "date": "2026-06-14",
        "kind": "people",
    },
    {
        "title_key": "mock.announcement.office.title",
        "body_key": "mock.announcement.office.body",
        "date": "2026-06-12",
        "kind": "office",
    },
    {
        "title_key": "mock.announcement.security.title",
        "body_key": "mock.announcement.security.body",
        "date": "2026-06-10",
        "kind": "security",
    },
)

GOALS: tuple[dict[str, object], ...] = (
    {
        "title_key": "mock.goal.quality.title",
        "progress": 72,
        "due": date(2026, 9, 30),
        "status": "active",
    },
    {
        "title_key": "mock.goal.automation.title",
        "progress": 45,
        "due": date(2026, 12, 15),
        "status": "active",
    },
    {
        "title_key": "mock.goal.mentoring.title",
        "progress": 100,
        "due": date(2026, 6, 30),
        "status": "done",
    },
)

COURSES: tuple[dict[str, object], ...] = (
    {
        "title_key": "mock.course.privacy.title",
        "provider": "StaffLoop Academy",
        "progress": 80,
        "hours": 2,
    },
    {
        "title_key": "mock.course.feedback.title",
        "provider": "People Lab",
        "progress": 30,
        "hours": 3,
    },
    {"title_key": "mock.course.excel.title", "provider": "Internal", "progress": 100, "hours": 4},
)

REVIEWS: tuple[dict[str, str], ...] = (
    {"period": "2025 H2", "rating": "4.4", "summary_key": "mock.review.last", "status": "done"},
    {"period": "2026 H1", "rating": "4.6", "summary_key": "mock.review.current", "status": "done"},
    {"period": "2026 H2", "rating": "—", "summary_key": "mock.review.next", "status": "draft"},
)

PAYSLIPS: tuple[dict[str, object], ...] = (
    {"period": "2026-05", "gross": Decimal("19500"), "net": Decimal("15990"), "status": "paid"},
    {"period": "2026-04", "gross": Decimal("19500"), "net": Decimal("15990"), "status": "paid"},
    {"period": "2026-03", "gross": Decimal("19500"), "net": Decimal("15990"), "status": "paid"},
)

SCHEDULE: tuple[dict[str, str], ...] = (
    {"day_key": "common.weekday.mon", "hours": "09:00–18:00", "mode": "mock.status.office"},
    {"day_key": "common.weekday.tue", "hours": "09:00–18:00", "mode": "mock.status.office"},
    {"day_key": "common.weekday.wed", "hours": "09:00–18:00", "mode": "mock.status.remote"},
    {"day_key": "common.weekday.thu", "hours": "09:00–18:00", "mode": "mock.status.office"},
    {"day_key": "common.weekday.fri", "hours": "09:00–16:30", "mode": "mock.status.remote"},
)


def people() -> tuple[MockPerson, ...]:
    return PEOPLE


def person(slug: str) -> MockPerson | None:
    return next((item for item in PEOPLE if item.slug == slug), None)


def person_for_name(name: str) -> MockPerson | None:
    return next((item for item in PEOPLE if item.name == name), None)


def person_for_profile(profile: AccessProfile) -> MockPerson:
    found = person_for_name(profile.display_name)
    if found is not None:
        return found
    return MockPerson(
        "me",
        profile.display_name,
        profile.primary_role_code or "employee",
        "mock.title.employee",
        "mock.unit.delivery",
        profile.email,
        "+373 22 000 000",
        "@staffloop",
        "@staffloop:staffloop.md",
        "Chișinău",
        None,
        date(2024, 1, 15),
        date(1994, 6, 15),
        ("Collaboration", "Ownership", "Communication"),
        "mock.bio.fallback",
        "mock.status.office",
        "success",
        "B1",
        Decimal("0"),
        0,
        Decimal("4.0"),
        date(2027, 1, 15),
        ("Workspace",),
    )


def manager_of(item: MockPerson) -> MockPerson | None:
    return person(item.manager_slug) if item.manager_slug else None


def direct_reports(item: MockPerson) -> tuple[MockPerson, ...]:
    return tuple(person for person in PEOPLE if person.manager_slug == item.slug)


def directory(*, query: str = "", unit: str = "", role: str = "") -> tuple[MockPerson, ...]:
    needle = query.strip().casefold()
    return tuple(
        item
        for item in PEOPLE
        if (not needle or needle in item.name.casefold() or needle in item.email.casefold())
        and (not unit or item.unit_key == unit)
        and (not role or item.role_code == role)
    )


def units() -> tuple[str, ...]:
    return tuple(sorted({item.unit_key for item in PEOPLE}))


def upcoming_events(*, kind: str = "") -> tuple[MockEvent, ...]:
    return tuple(event for event in EVENTS if not kind or event.kind == kind)


def birthdays() -> tuple[MockPerson, ...]:
    return tuple(sorted(PEOPLE, key=lambda item: (item.birthday.month, item.birthday.day)))[:4]


def team_for(item: MockPerson) -> tuple[MockPerson, ...]:
    reports = direct_reports(item)
    if reports:
        return reports
    if item.manager_slug:
        manager = person(item.manager_slug)
        if manager is not None:
            return tuple(
                colleague for colleague in PEOPLE if colleague.manager_slug == manager.slug
            )
    return (item,)


def payslips_for(person: MockPerson) -> tuple[dict[str, object], ...]:
    gross = person.salary
    net = (gross * Decimal("0.82")).quantize(Decimal("0.01"))
    return tuple(
        {
            "period": item["period"],
            "gross": gross,
            "net": net,
            "status": item["status"],
        }
        for item in PAYSLIPS
    )
