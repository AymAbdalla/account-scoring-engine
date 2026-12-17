"""Creates the engine's property group and nine properties in a HubSpot developer test account.

Run it once, before the first write. It is safe to run again: it creates only
what is missing, and never changes or deletes a property that exists. If an
existing one is wrong, it stops and says what to fix in HubSpot.

It needs the scope crm.schemas.companies.write. Once it has run, that scope can
be taken off the key, because nothing else uses it.

Run from the project folder:  python setup_hubspot.py
"""
import time

import requests

from hubspot.client import HubSpotError, load_definition, property_problems, run_command


def main(environ=None, http=requests, wait=time.sleep):
    """Run the setup. The arguments are only passed in by the tests."""
    run_command("HubSpot setup", set_up, environ, http, wait)


def set_up(hubspot):
    definition = load_definition()
    group, properties = definition["group"], definition["properties"]
    existing = hubspot.read_properties()
    print("Connected to a HubSpot developer test account.")
    stop_if_wrong(definition, existing)

    if group["name"] not in hubspot.read_groups():
        hubspot.create_group(group)
        print('Created the property group "{}".'.format(group["label"]))

    missing = [wanted for wanted in properties if wanted["name"] not in existing]
    for wanted in missing:
        hubspot.create_property(wanted, group["name"])
        print("  Created {}".format(wanted["label"]))
        if wanted.get("hasUniqueValue"):
            # HubSpot sets "unique" only when a property is created, and every
            # later run depends on it, so check it before making the rest.
            stop_if_wrong(definition, hubspot.read_properties())

    problems = property_problems(definition, hubspot.read_properties())
    if problems:
        raise HubSpotError("the properties are not right after setup:\n  " + "\n  ".join(problems))
    print("Created {} properties; {} were already there.".format(len(missing), len(properties) - len(missing)))


def stop_if_wrong(definition, existing):
    problems = property_problems(definition, existing, missing_is_a_problem=False)
    if problems:
        raise HubSpotError(
            "a property that exists is wrong, and this program never changes or deletes one. "
            "Delete it by hand in HubSpot, then run this again:\n  " + "\n  ".join(problems)
        )


if __name__ == "__main__":
    main()
