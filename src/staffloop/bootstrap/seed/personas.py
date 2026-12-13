"""Synthetic demo personas from SPEC/06_SEED.yaml.

The seed is synthetic: every email uses ``.invalid``, every identifier is fictitious, and no
password, CV, medical detail or document content is stored. Account credentials are runtime
artifacts (T03), so this module creates identities but no local credential.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from uuid import UUID

from staffloop.bootstrap.seed.catalogues import DEMO_CLOCK, SEED_VERSION

ORG_ID = UUID("01000000-0000-4000-8000-000000000001")
MGMT_UNIT_ID = UUID("02000000-0000-4000-8000-000000000001")
HR_UNIT_ID = UUID("02000000-0000-4000-8000-000000000002")
DOCS_UNIT_ID = UUID("02000000-0000-4000-8000-000000000003")
FIN_UNIT_ID = UUID("02000000-0000-4000-8000-000000000004")
TECH_UNIT_ID = UUID("02000000-0000-4000-8000-000000000005")

CREATED_AT = datetime(2025, 12, 1, tzinfo=UTC)
DEMO_INSTANT = datetime.fromisoformat(DEMO_CLOCK)
HR_DISABLED_AT = datetime(2026, 4, 2, tzinfo=UTC)
HR_LAST_LOGIN = datetime(2026, 4, 1, 14, 20, tzinfo=UTC)

ORGANIZATION: dict[str, object] = {
    "id": ORG_ID,
    "code": "STAFFLOOP-DEMO",
    "name": "Acme Demo",
    "legal_name": "ACME DEMO SRL (synthetic demo tenant)",
    "country_code": "MD",
    "timezone": "Europe/Chisinau",
    "default_locale": "ru",
    "idno": "1002600012345",
    "address": "Chisinau, bd. Exemplu 1 (synthetic)",
    "bank_name": "Banca de Exemplu S.A. (synthetic)",
    "bank_iban": "MD00SYN00000000000000001",
    "base_currency": "MDL",
    "created_at": CREATED_AT,
    "updated_at": CREATED_AT,
    "version": 0,
}

ORG_UNITS: tuple[dict[str, object], ...] = (
    {
        "id": MGMT_UNIT_ID,
        "organization_id": ORG_ID,
        "parent_id": None,
        "code": "MGMT",
        "name": "Management",
        "unit_type": "company",
        "path": f"/{MGMT_UNIT_ID}/",
        "cost_center": "CC-100",
        "headcount_target": 25,
        "is_active": True,
        "created_at": CREATED_AT,
        "updated_at": CREATED_AT,
        "version": 0,
    },
    {
        "id": HR_UNIT_ID,
        "organization_id": ORG_ID,
        "parent_id": MGMT_UNIT_ID,
        "code": "HRADM",
        "name": "HR & Admin",
        "unit_type": "department",
        "path": f"/{MGMT_UNIT_ID}/{HR_UNIT_ID}/",
        "cost_center": "CC-200",
        "headcount_target": 4,
        "is_active": True,
        "created_at": CREATED_AT,
        "updated_at": CREATED_AT,
        "version": 0,
    },
    {
        "id": DOCS_UNIT_ID,
        "organization_id": ORG_ID,
        "parent_id": MGMT_UNIT_ID,
        "code": "DOCS",
        "name": "Document Services",
        "unit_type": "department",
        "path": f"/{MGMT_UNIT_ID}/{DOCS_UNIT_ID}/",
        "cost_center": "CC-300",
        "headcount_target": 12,
        "is_active": True,
        "created_at": CREATED_AT,
        "updated_at": CREATED_AT,
        "version": 0,
    },
    {
        "id": FIN_UNIT_ID,
        "organization_id": ORG_ID,
        "parent_id": MGMT_UNIT_ID,
        "code": "FIN",
        "name": "Finance",
        "unit_type": "department",
        "path": f"/{MGMT_UNIT_ID}/{FIN_UNIT_ID}/",
        "cost_center": "CC-400",
        "headcount_target": 5,
        "is_active": True,
        "created_at": CREATED_AT,
        "updated_at": CREATED_AT,
        "version": 0,
    },
    {
        "id": TECH_UNIT_ID,
        "organization_id": ORG_ID,
        "parent_id": MGMT_UNIT_ID,
        "code": "TECH",
        "name": "Technology",
        "unit_type": "department",
        "path": f"/{MGMT_UNIT_ID}/{TECH_UNIT_ID}/",
        "cost_center": "CC-500",
        "headcount_target": 6,
        "is_active": True,
        "created_at": CREATED_AT,
        "updated_at": CREATED_AT,
        "version": 0,
    },
)


def person_id(index: int) -> UUID:
    return UUID(f"04000000-0000-4000-8000-{index:012d}")


def user_id(index: int) -> UUID:
    return UUID(f"05000000-0000-4000-8000-{index:012d}")


def identity_id(index: int) -> UUID:
    return UUID(f"2a000000-0000-4000-8000-{index:012d}")


def assignment_id(index: int) -> UUID:
    return UUID(f"2b000000-0000-4000-8000-{index:012d}")


def role_id(index: int) -> UUID:
    return UUID(f"2c000000-0000-4000-8000-{index:012d}")


@dataclass(frozen=True, slots=True)
class PersonSeed:
    index: int
    first_name: str
    last_name: str
    birth_date: date
    email: str
    phone: str
    national_id: str
    address: str = "Chisinau, str. Exemplu 1 (synthetic)"


PEOPLE: tuple[PersonSeed, ...] = (
    PersonSeed(
        1,
        "Andrei",
        "Rusu",
        date(1980, 7, 22),
        "andrei.rusu@example.invalid",
        "+37300000001",
        "2000000000001",
    ),
    PersonSeed(
        2,
        "Maria",
        "Ionescu",
        date(1988, 11, 2),
        "maria.ionescu@example.invalid",
        "+37300000002",
        "2000000000002",
    ),
    PersonSeed(
        3,
        "Cristina",
        "Borta",
        date(1995, 5, 19),
        "cristina.borta@example.invalid",
        "+37300000003",
        "2000000000003",
    ),
    PersonSeed(
        4,
        "Dmitri",
        "Ceban",
        date(1983, 2, 8),
        "dmitri.ceban@example.invalid",
        "+37300000004",
        "2000000000004",
    ),
    PersonSeed(
        5,
        "Ana",
        "Munteanu",
        date(1990, 9, 30),
        "ana.munteanu@example.invalid",
        "+37300000005",
        "2000000000005",
    ),
    PersonSeed(
        6,
        "Ion",
        "Ciobanu",
        date(1996, 1, 27),
        "ion.ciobanu@example.invalid",
        "+37300000006",
        "2000000000006",
    ),
    PersonSeed(
        7,
        "Tatiana",
        "Lupu",
        date(1993, 6, 11),
        "tatiana.lupu@example.invalid",
        "+37300000007",
        "2000000000007",
    ),
    PersonSeed(
        8,
        "Sergiu",
        "Rotaru",
        date(1998, 4, 5),
        "sergiu.rotaru@example.invalid",
        "+37300000008",
        "2000000000008",
    ),
    PersonSeed(
        9,
        "Natalia",
        "Cojocaru",
        date(1994, 12, 12),
        "natalia.cojocaru@example.invalid",
        "+37300000009",
        "2000000000009",
    ),
    PersonSeed(
        10,
        "Pavel",
        "Moraru",
        date(1991, 8, 24),
        "pavel.moraru@example.invalid",
        "+37300000010",
        "2000000000010",
    ),
    PersonSeed(
        11,
        "Victor",
        "Spinei",
        date(1979, 10, 3),
        "victor.spinei@example.invalid",
        "+37300000011",
        "2000000000011",
    ),
    PersonSeed(
        12,
        "Olga",
        "Bejan",
        date(1987, 3, 21),
        "olga.bejan@example.invalid",
        "+37300000012",
        "2000000000012",
    ),
    PersonSeed(
        13,
        "Irina",
        "Cazacu",
        date(1999, 7, 17),
        "irina.cazacu@example.invalid",
        "+37300000013",
        "2000000000013",
    ),
    PersonSeed(
        14,
        "Elena",
        "Popescu",
        date(1975, 3, 14),
        "elena.popescu@example.invalid",
        "+37300000014",
        "2000000000014",
    ),
    PersonSeed(
        15,
        "Alexandru",
        "Ursu",
        date(1992, 3, 18),
        "alexandru.ursu@example.invalid",
        "+37300000101",
        "2000000000015",
        address="Chisinau, str. Exemplu 2 (synthetic)",
    ),
    PersonSeed(
        16,
        "Diana",
        "Popa",
        date(1997, 9, 7),
        "diana.popa@example.invalid",
        "+37300000102",
        "2000000000016",
        address="Chisinau, str. Exemplu 2 (synthetic)",
    ),
    PersonSeed(
        17,
        "Mihai",
        "Gavril",
        date(1989, 12, 1),
        "mihai.gavril@example.invalid",
        "+37300000103",
        "2000000000017",
        address="Chisinau, str. Exemplu 2 (synthetic)",
    ),
)

PEOPLE_ROWS: tuple[dict[str, object], ...] = tuple(
    {
        "id": person_id(person.index),
        "organization_id": ORG_ID,
        "first_name": person.first_name,
        "last_name": person.last_name,
        "middle_name": None,
        "birth_date": person.birth_date,
        "email": person.email,
        "phone": person.phone,
        "national_id": person.national_id,
        "address": person.address,
        "locale": "ru",
        "created_at": CREATED_AT,
        "updated_at": CREATED_AT,
        "version": 0,
    }
    for person in PEOPLE
)


@dataclass(frozen=True, slots=True)
class UserSeed:
    index: int
    status: str
    role_code: str
    scope_type: str
    scope_id: UUID | None = None
    deactivated_at: datetime | None = None
    deactivation_reason: str | None = None
    last_login_at: datetime | None = None

    @property
    def person(self) -> PersonSeed:
        return PEOPLE[self.index - 1]

    @property
    def email(self) -> str:
        return self.person.email

    @property
    def identifier(self) -> UUID:
        return user_id(self.index)


USERS: tuple[UserSeed, ...] = (
    UserSeed(
        1, "active", "director", "company", last_login_at=datetime(2026, 6, 15, 5, 11, tzinfo=UTC)
    ),
    UserSeed(
        2,
        "disabled",
        "hr",
        "company",
        deactivated_at=HR_DISABLED_AT,
        deactivation_reason="maternity_leave_delegation",
        last_login_at=HR_LAST_LOGIN,
    ),
    UserSeed(
        3, "active", "employee", "self", last_login_at=datetime(2026, 6, 15, 5, 13, tzinfo=UTC)
    ),
    UserSeed(
        4,
        "active",
        "manager",
        "org_unit",
        DOCS_UNIT_ID,
        last_login_at=datetime(2026, 6, 15, 5, 14, tzinfo=UTC),
    ),
    UserSeed(
        5, "active", "employee", "self", last_login_at=datetime(2026, 6, 15, 5, 15, tzinfo=UTC)
    ),
    UserSeed(
        6, "active", "employee", "self", last_login_at=datetime(2026, 6, 15, 5, 16, tzinfo=UTC)
    ),
    UserSeed(
        7, "active", "employee", "self", last_login_at=datetime(2026, 6, 15, 5, 17, tzinfo=UTC)
    ),
    UserSeed(
        8, "active", "employee", "self", last_login_at=datetime(2026, 6, 15, 5, 18, tzinfo=UTC)
    ),
    UserSeed(
        9, "active", "employee", "self", last_login_at=datetime(2026, 6, 15, 5, 19, tzinfo=UTC)
    ),
    UserSeed(
        10, "active", "employee", "self", last_login_at=datetime(2026, 6, 15, 5, 20, tzinfo=UTC)
    ),
    UserSeed(
        11,
        "active",
        "manager",
        "org_unit",
        FIN_UNIT_ID,
        last_login_at=datetime(2026, 6, 15, 5, 21, tzinfo=UTC),
    ),
    UserSeed(
        12,
        "active",
        "accountant",
        "company",
        last_login_at=datetime(2026, 6, 15, 5, 22, tzinfo=UTC),
    ),
    UserSeed(
        13, "active", "employee", "self", last_login_at=datetime(2026, 6, 15, 5, 23, tzinfo=UTC)
    ),
    UserSeed(
        14, "active", "owner", "company", last_login_at=datetime(2026, 6, 10, 9, 0, tzinfo=UTC)
    ),
)

USERS_ROWS: tuple[dict[str, object], ...] = tuple(
    {
        "id": user.identifier,
        "organization_id": ORG_ID,
        "person_id": person_id(user.index),
        "status": user.status,
        "preferred_locale": "ru",
        "is_demo": True,
        "last_login_at": user.last_login_at,
        "deactivated_at": user.deactivated_at,
        "deactivation_reason": user.deactivation_reason,
        "created_at": CREATED_AT,
        "updated_at": CREATED_AT,
        "version": 0,
    }
    for user in USERS
)

AUTH_IDENTITIES: tuple[dict[str, object], ...] = tuple(
    {
        "id": identity_id(user.index),
        "organization_id": ORG_ID,
        "user_id": user.identifier,
        "provider": "local",
        "issuer": "staffloop",
        "subject": str(user.identifier),
        "email_at_provider": user.email,
        "email_verified": True,
        "created_at": CREATED_AT,
        "last_used_at": user.last_login_at,
    }
    for user in USERS
)

ROLE_IDS: dict[str, UUID] = {
    "employee": role_id(1),
    "manager": role_id(2),
    "director": role_id(3),
    "hr": role_id(4),
    "accountant": role_id(5),
    "owner": role_id(6),
}

ASSIGNMENTS: tuple[dict[str, object], ...] = tuple(
    {
        "id": assignment_id(user.index),
        "user_id": user.identifier,
        "role_id": ROLE_IDS[user.role_code],
        "scope_type": user.scope_type,
        "scope_id": user.scope_id,
        "valid_from": CREATED_AT,
        "valid_to": None,
        "granted_by_user_id": None,
        "reason": "seed",
        "created_at": CREATED_AT,
        "updated_at": CREATED_AT,
        "version": 0,
    }
    for user in USERS
)

DEMO_STATE: dict[str, object] = {
    "id": UUID("26000000-0000-4000-8000-000000000001"),
    "organization_id": ORG_ID,
    "timezone": "Europe/Chisinau",
    "clock_instant": DEMO_INSTANT,
    "clock_frozen": True,
    "seed_version": SEED_VERSION,
    "anchor": {
        "hr_user_id": str(user_id(2)),
        "hr_user_active": False,
        "delegate_user_id": str(user_id(1)),
        "director_user_id": str(user_id(1)),
        "owner_user_id": str(user_id(14)),
        "seed_slice": "identity_rbac_employment_absences_hiring",
    },
    "ledger_seq": 0,
    "reset_count": 0,
    "last_reset_at": None,
    "created_at": DEMO_INSTANT,
    "updated_at": DEMO_INSTANT,
    "version": 0,
}
