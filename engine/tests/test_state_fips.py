# These tests check the widened county FIPS type (06-DESIGN D-2.4): any five digit
# code whose two digit state prefix is in the state registry is accepted, others are
# refused. Session V03 made them.
import pytest
from b2p.manifests import STATE_FIPS, CountyFips
from pydantic import TypeAdapter, ValidationError

FIPS: TypeAdapter[str] = TypeAdapter(CountyFips)


@pytest.mark.parametrize("code", ["12001", "09001", "49035", "12086"])
def test_county_fips_of_a_registered_state_is_accepted(code: str) -> None:
    assert FIPS.validate_python(code) == code


# Arabic-Indic and fullwidth digits are not ASCII digits, so the pattern refuses them.
ARABIC_12001 = "12\u0660\u0660\u0661"
FULLWIDTH_12001 = "\uff11\uff12\uff10\uff10\uff11"


@pytest.mark.parametrize(
    "code",
    ["99001", "1201", "120011", "12a01", "", ARABIC_12001, FULLWIDTH_12001],
)
def test_county_fips_outside_the_registry_or_malformed_is_refused(code: str) -> None:
    with pytest.raises(ValidationError):
        FIPS.validate_python(code)


def test_state_registry_names_florida_connecticut_and_utah() -> None:
    assert STATE_FIPS == {"09": "Connecticut", "12": "Florida", "49": "Utah"}
