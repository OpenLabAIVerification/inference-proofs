"""PM-1, PM-2 and the float-format rule (STANDARD.md §4.5) agree: a declared bf16 for an fp16
workload is a valid substitution (another float format), and W8A8 for int8 is the same
precision, so it needs none."""

from iproofs.validate.precision import same_precision, substitution_problem


def test_another_float_format_is_a_declarable_substitution() -> None:
    assert not same_precision("fp16", "bf16")  # PM-1 asks for a declaration
    assert substitution_problem("fp16", "bf16") is None  # and PM-2 accepts it


def test_another_name_of_the_same_integer_scheme_is_no_substitution() -> None:
    assert same_precision("int8", "W8A8")  # PM-1 asks for nothing
    assert "no substitution to declare" in str(substitution_problem("int8", "W8A8"))
