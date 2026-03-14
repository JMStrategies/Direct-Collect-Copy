import os
from openai import OpenAI
import openai  # Import this to access the version attribute
import re
from config_reader import TOMLConfig

def determine_gender(name):
    # Trim whitespace
    name = name.strip()

    # Return a default gender if the name is empty
    if not name:
        return "Unknown"

    # Extract name from parentheses or quotes if present
    match = re.search(r"\((.*?)\)|\"(.*?)\"|\'(.*?)\'", name)
    if match:
        name = match.group(1) or match.group(2) or match.group(3)

    # Split the name if it contains '&' or 'and' and keep the left part
    if "&" in name:
        name = name.split("&")[0].strip()
    elif " and " in name:
        name = name.split(" and ")[0].strip()

    _config = TOMLConfig(os.path.join("config_data", "OCA.toml"))
    client = OpenAI(api_key=_config.get_value("api_key"))
    MODEL = "gpt-4"

    # Call the OpenAI API to determine gender
    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {
                "role": "system",
                "content": "You are a helpful assistant that determines the gender typically associated with a name.",
            },
            {
                "role": "user",
                "content": f"Return just the gender typically associated with this name '{name}', but if it is clearly a business or organization, return 'Organization'. If it is a person's name, choose from one of the following: (male, female, mostly_male, mostly_female, unknown).",
            },
        ],
        temperature=0.1,
    )

    # Extract the gender from the response
    gender = response.choices[0].message.content.strip().capitalize()

    return gender

# Print the OpenAI library version
print(openai.__version__)
print(determine_gender("Eric"))
