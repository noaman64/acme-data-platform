"""The pretend people, and the untidy ways their details get written down."""

from dataclasses import dataclass, field
from random import Random
from uuid import UUID

FIRST_NAMES = (
    "Olivia Amelia Isla Ava Freya Lily Florence Grace Willow Sophie Emily Chloe Jessica Hannah "
    "Charlotte Katherine Elizabeth Margaret Susan Patricia Aisha Fatima Priya Mei Zofia Niamh "
    "Noah Oliver George Arthur Leo Harry Jack Henry Thomas William James Daniel Samuel Joseph "
    "Robert Michael David Andrew Peter Mohammed Ibrahim Arjun Wei Jakub Rhys Callum Hamish Owen"
).split()
LAST_NAMES = (
    "Smith Jones Taylor Brown Williams Wilson Johnson Davies Patel Robinson Wright Thompson Evans "
    "Walker White Roberts Green Hall Wood Harris Martin Jackson Clarke Lewis Scott Turner Hill "
    "Cooper Ward Moore Morris Clark Lee King Baker Harrison Morgan Allen James Khan Ahmed Hughes "
    "Edwards Campbell Mitchell Stewart Macdonald Reid Murray Fraser Kelly Murphy Byrne Singh Kaur "
    "Begum Hussain Ali Shah Chen Wong Nowak Kowalski Griffiths Llewellyn Bennett Carter Shaw Gray "
    "Pearson Holmes Dixon Hunt Palmer Webb Rogers Fletcher Barnes Knight Marshall Butler Russell "
    "O'Brien O'Neill Smith-Jones Barker Chapman Dean Ellis Foster Gibson Hart Ingram Kerr Lowe"
).split()
STREETS = "High Street,Station Road,Church Lane,Mill Road,Park Avenue,The Green,Queens Road".split(
    ","
)
# Town, region, and the first part of its postcodes.
TOWNS = (
    ("Edinburgh", "Scotland", "EH"),
    ("Glasgow", "Scotland", "G"),
    ("Leeds", "Yorkshire and the Humber", "LS"),
    ("Sheffield", "Yorkshire and the Humber", "S"),
    ("Manchester", "North West", "M"),
    ("Liverpool", "North West", "L"),
    ("Newcastle", "North East", "NE"),
    ("Birmingham", "West Midlands", "B"),
    ("Nottingham", "East Midlands", "NG"),
    ("Norwich", "East of England", "NR"),
    ("London", "London", "SE"),
    ("London", "London", "NW"),
    ("Reading", "South East", "RG"),
    ("Southampton", "South East", "SO"),
    ("Bristol", "South West", "BS"),
    ("Exeter", "South West", "EX"),
    ("Cardiff", "Wales", "CF"),
    ("Swansea", "Wales", "SA"),
)


@dataclass(frozen=True, slots=True)
class Home:
    address_line: str
    town: str
    region: str
    postcode: str


@dataclass(slots=True)
class Person:
    person_id: UUID
    number: int
    first_name: str
    last_name: str
    home: Home
    member_no: str | None
    # The date they are next free to travel, as a day number.
    free_from: int = 0
    emails: list[str] = field(default_factory=list)

    @property
    def phone(self) -> str:
        """The digits after +44. Unique, and starts with 7199, which no network is known to use."""
        return f"7199{self.number:06d}"


def make_id(rng: Random) -> UUID:
    return UUID(int=rng.getrandbits(128), version=4)


def make_home(rng: Random) -> Home:
    town, region, area = rng.choice(TOWNS)
    # Real postcodes never end in the letters C, I, K, M, O or V, so nobody lives at these.
    ending = f"{rng.randint(1, 9)}{rng.choice('CIKMOV')}{rng.choice('CIKMOV')}"
    postcode = f"{area}{rng.randint(1, 20)} {ending}"
    return Home(f"{rng.randint(1, 180)} {rng.choice(STREETS)}", town, region, postcode)


def make_person(rng: Random, number: int, loyalty_share: float) -> Person:
    person = Person(
        person_id=make_id(rng),
        number=number,
        first_name=rng.choice(FIRST_NAMES),
        last_name=rng.choice(LAST_NAMES),
        home=make_home(rng),
        member_no=f"AC{100000 + number}" if rng.random() < loyalty_share else None,
    )
    person.emails.append(make_email(rng, person))
    return person


def make_email(rng: Random, person: Person) -> str:
    """The number keeps it unique. These endings are reserved, so nobody can receive mail there."""
    first, last = person.first_name.lower(), person.last_name.lower().replace("'", "")
    name = rng.choice((f"{first}.{last}", f"{first[0]}{last}", f"{last}{first[0]}"))
    return f"{name}{person.number}@example.{rng.choice(('com', 'org', 'net'))}"


def write_phone(rng: Random, person: Person) -> str:
    """People write the same number in different ways."""
    digits = person.phone
    return rng.choice(
        (
            f"0{digits}",
            f"0{digits[:4]} {digits[4:]}",
            f"+44{digits}",
            f"+44 (0){digits[:4]} {digits[4:]}",
        )
    )


def write_email(rng: Random, email: str) -> str:
    style = rng.random()
    return email.upper() if style < 0.03 else email.capitalize() if style < 0.12 else email


def break_email(rng: Random, email: str) -> str:
    return rng.choice(
        (email.replace("@", ""), email.replace("@", " at "), email.split("@")[0], "n/a")
    )


def mistype(rng: Random, name: str) -> str:
    """Swap two neighbouring letters."""
    if len(name) < 4:
        return name
    place = rng.randint(1, len(name) - 2)
    return name[:place] + name[place + 1] + name[place] + name[place + 2 :]
