"""Numbers as words, for the voice only. The neural voices misread digits: ₹2,300 came out as "two thousand"."""
import re

_ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
         "seventeen eighteen nineteen").split()
_TENS = "zero ten twenty thirty forty fifty sixty seventy eighty ninety".split()
_MONTHS = ("January February March April May June July August September October November December").split()
_COINS = {"₹": ("rupee", "paisa", "paise"), "$": ("dollar", "cent", "cents"),
          "€": ("euro", "cent", "cents"), "£": ("pound", "penny", "pence")}
_WESTERN = ((10**9, "billion"), (10**6, "million"), (1000, "thousand"), (100, "hundred"))
_INDIAN = ((10**7, "crore"), (10**5, "lakh"), (1000, "thousand"), (100, "hundred"))


def words(n: int, scale=_WESTERN) -> str:
    if n < 20:
        return _ONES[n]
    if n < 100:
        return _TENS[n // 10] + (f"-{_ONES[n % 10]}" if n % 10 else "")
    for size, name in scale:
        if n >= size:
            rest = n % size
            return f"{words(n // size, scale)} {name}" + (f"{' and' if rest < 100 else ''} {words(rest, scale)}" if rest else "")
    raise AssertionError


def _digits(text: str) -> str:
    return " ".join(_ONES[int(c)] for c in text)


def _number(text: str, indian: bool = False) -> str:
    whole, _, part = text.partition(".")
    indian = indian or bool(re.search(r"\d,\d\d,\d{3}$", whole))
    plain = whole.replace(",", "")
    if len(plain) > 12 or ("," not in whole and (len(plain) > 7 or (len(plain) > 1 and plain[0] == "0"))):
        said = _digits(plain)  # a phone number or a code
    else:
        said = words(int(plain), _INDIAN if indian else _WESTERN)
    return said + (f" point {_digits(part)}" if part else "")


def _year(n: int) -> str:
    if n % 1000 < 10:
        return words(n)
    return f"{words(n // 100)} " + ("hundred" if n % 100 == 0 else words(n % 100) if n % 100 > 9 else f"oh {words(n % 100)}")


def _time(m) -> str:
    hour, minute, half = int(m[1]), int(m[2]), (m[3] or "").replace(".", "").upper()
    if hour > 23 or minute > 59:
        return m[0]
    said = words(hour)
    if minute:
        said += f" {words(minute)}" if minute > 9 else f" oh {words(minute)}"
    elif not half:
        said += " o'clock" if 0 < hour < 13 else " hundred"
    return said + (f" {half[0]} M" if half else "")


def _date(day: str, month: str, year: str, original: str) -> str:
    d, m = int(day), int(month)
    if m > 12 >= d:
        d, m = m, d
    if not (1 <= d <= 31 and 1 <= m <= 12):
        return original
    return f"{words(d)} {_MONTHS[m - 1]} {_year(int(year))}"


def _money(m) -> str:
    coin, cent, cents = _COINS[m[1]]
    amount, scale = m[2], m[3]
    whole, _, part = amount.partition(".")
    if scale or len(part) not in (0, 2):
        return f"{_number(amount, m[1] == '₹')}{' ' + scale if scale else ''} {coin}s"
    n, small = int(whole.replace(",", "")), int(part or 0)
    said = f"{_number(whole, m[1] == '₹')} {coin}{'' if n == 1 else 's'}"
    return said + (f" and {words(small)} {cent if small == 1 else cents}" if small else "")


_NUM = r"\d[\d,]*(?<!,)(?:\.\d+)?"


def numbers(text: str) -> str:
    text = re.sub(r"\bRs\.?\s?(?=\d)", "₹", text)
    text = re.sub(rf"([₹$€£])\s?({_NUM})(?:\s?(lakh|crore|thousand|million|billion)\b)?", _money, text)
    text = re.sub(r"(?i)(?<![\w:.])(\d{1,2}):(\d{2})(?::\d{2})?(?![\d:])(?:\s?([ap]m\b|[ap]\.m\b\.?))?", _time, text)
    text = re.sub(r"(?i)(?<![\w:.])(\d{1,2})\s?([ap])m\b", lambda m: f"{words(int(m[1]))} {m[2].upper()} M", text)
    text = re.sub(r"(?<![\w/])(\d{1,2})/(\d{1,2})/(\d{4})(?![\w/])", lambda m: _date(m[1], m[2], m[3], m[0]), text)
    text = re.sub(r"(?<![\w-])(\d{4})-(\d{2})-(\d{2})(?![\w-])", lambda m: _date(m[3], m[2], m[1], m[0]), text)
    text = re.sub(r"(?<![\w.])\d+(?:\.\d+){2,}(?![\w.]?\d)",
                  lambda m: " point ".join(words(int(p)) if len(p) < 4 else _digits(p) for p in m[0].split(".")), text)
    text = re.sub(r"(?<![\w.,])(?:1[1-9]|20)\d\d(?![\w,.]?\d|\w)", lambda m: _year(int(m[0])), text)
    text = re.sub(r"(?<=\d)\s?km/h\b", " kilometres per hour", text)
    text = re.sub(rf"(?<![\w.,-])-(?={_NUM}(?!\w))", "minus ", text)
    text = re.sub(rf"(?<![\w.,])({_NUM})(?!\w)(%?)", lambda m: _number(m[1]) + (" percent" if m[2] else ""), text)
    return text
