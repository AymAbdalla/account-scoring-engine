"""Checks that the engine can use HubSpot. It only reads; it changes nothing there.

It confirms that the service key works, that the account is a developer test
account, and that each of the nine properties exists with the right type and
choices, with Sample ID unique.

Run from the project folder:  python check_hubspot.py
"""
import time

import requests

from hubspot.client import HubSpotError, load_definition, property_problems, run_command


def main(environ=None, http=requests, wait=time.sleep):
    """Run the check. The arguments are only passed in by the tests."""
    run_command("HubSpot check", check, environ, http, wait)


def check(hubspot):
    definition = load_definition()
    existing = hubspot.read_properties()
    print("Connected to a HubSpot developer test account.")
    problems = property_problems(definition, existing)
    if problems:
        raise HubSpotError("the properties are not right:\n  " + "\n  ".join(problems))
    print("All {} properties are there, with the right types and choices, and Sample ID is unique.".format(
        len(definition["properties"])))


if __name__ == "__main__":
    main()
