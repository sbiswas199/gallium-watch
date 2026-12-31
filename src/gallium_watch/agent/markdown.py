"""Write text and links from outside, such as headlines, so they cannot act as Markdown or HTML."""


def escape(text: str) -> str:
    for character in "\\`*_[]<>|":
        text = text.replace(character, "\\" + character)
    return text


def target(url: str) -> str:
    """The address as it goes between the parentheses of a link."""
    codes = {"(": "%28", ")": "%29", "<": "%3C", ">": "%3E", " ": "%20"}
    return "".join(codes.get(character, character) for character in url)


def link(text: str, url: str) -> str:
    return f"[{escape(text)}]({target(url)})"
