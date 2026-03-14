# -----------------------------------------------------------------------------
#  Purpose: This class encapsulates the voice to text capability in the
#           donation processing application.
# -----------------------------------------------------------------------------
#  Copyright (C) 2024 Light Castle, LLC. All Rights Reserved.
# -----------------------------------------------------------------------------
#  Permission to use, copy, modify, and distribute this software and its
#  documentation for use by Light Castle customers, without fee and without
#  a signed licensing agreement, is hereby granted, provided that the above
#  copyright notice, this paragraph appear in all copies, modifications,
#  and distributions.
#
#  Contact Light Castle, LLC, located in Orlando, FL, (407) 443-2744, for
#  other commercial licensing opportunities.
# -----------------------------------------------------------------------------

import os
import re
import uuid
import wave

import pyaudio
import requests
from thefuzz import process
from pydub import AudioSegment

from config_reader import TOMLConfig


class VoiceToText:
    def __init__(self, api_key):
        self.api_url = "https://transcribe.whisperapi.com"
        self.headers = {"Authorization": f"Bearer {api_key}"}

    def record_audio(
        self,
        output_file,
        duration=5,
        chunk_size=1024,
        sample_format=pyaudio.paInt16,
        channels=1,
        sample_rate=44100,
    ):
        print(f"Recording audio for {duration} seconds...")

        audio = pyaudio.PyAudio()

        stream = audio.open(
            format=sample_format,
            channels=channels,
            rate=sample_rate,
            frames_per_buffer=chunk_size,
            input=True,
        )

        frames = []

        for _ in range(int(sample_rate / chunk_size * duration)):
            data = stream.read(chunk_size)
            frames.append(data)

        print("Finished recording.")

        stream.stop_stream()
        stream.close()
        audio.terminate()

        wave_file = wave.open(output_file, "wb")
        wave_file.setnchannels(channels)
        wave_file.setsampwidth(audio.get_sample_size(sample_format))
        wave_file.setframerate(sample_rate)
        wave_file.writeframes(b"".join(frames))
        wave_file.close()

    def convert_wav_to_mp3(self, wav_file, mp3_file):
        sound = AudioSegment.from_wav(wav_file)
        sound.export(mp3_file, format="mp3")

    def get_text_from_audio(self, audio_file):
        with open(audio_file, "rb") as f:
            payload = {
                "file": {"file": f},
                "data": {
                    "fileType": "mp3",
                    "diarization": "false",
                    "numSpeakers": "2",
                    "language": "en",
                    "task": "transcribe",
                },
            }

            response = requests.post(
                self.api_url,
                headers=self.headers,
                files=payload["file"],
                data=payload["data"],
            )
            response_data = response.json()

        text = response_data.get("text", "")
        clean_text = re.sub(r"[^a-zA-Z0-9\s]", "", text)

        return clean_text

    def get_text_from_voice(self, duration=5):
        file_uuid = uuid.uuid4()
        wav_file = f"{file_uuid}.wav"
        mp3_file = f"{file_uuid}.mp3"

        try:
            self.record_audio(wav_file, duration=duration)
            self.convert_wav_to_mp3(wav_file, mp3_file)
            text = self.get_text_from_audio(mp3_file)
        finally:
            if os.path.exists(wav_file):
                os.remove(wav_file)
            if os.path.exists(mp3_file):
                os.remove(mp3_file)

        text = text.title()
        text = abbreviate_street_names(text)
        text = convert_state(text)

        if "THANK YOU".lower() in text.lower():
            return "No voice detected!"

        return text

    # This does no adjusting of the returned data except making it title.
    #
    def get_text_from_voice_raw(self, duration=5):
        file_uuid = uuid.uuid4()
        wav_file = f"{file_uuid}.wav"
        mp3_file = f"{file_uuid}.mp3"

        try:
            self.record_audio(wav_file, duration=duration)
            self.convert_wav_to_mp3(wav_file, mp3_file)
            text = self.get_text_from_audio(mp3_file)
        finally:
            if os.path.exists(wav_file):
                os.remove(wav_file)
            if os.path.exists(mp3_file):
                os.remove(mp3_file)

        text = text.title()

        if "THANK YOU".lower() in text.lower():
            return "No voice detected!"

        return text


def abbreviate_street_names(text):
    # Dictionary mapping full street suffixes to their abbreviations
    replacements = {
        "ALLEE": "Aly",
        "ALLEY": "Aly",
        "ALLY": "Aly",
        "ALY": "Aly",
        "ANEX": "Anx",
        "ANNEX": "Anx",
        "ANNX": "Anx",
        "ANX": "Anx",
        "APARTMENT": "Apt",
        "ARC": "Arc",
        "ARCADE": "Arc",
        "AV": "Ave",
        "AVE": "Ave",
        "AVEN": "Ave",
        "AVENU": "Ave",
        "AVENUE": "Ave",
        "AVN": "Ave",
        "AVNUE": "Ave",
        "BAYOO": "Byu",
        "BAYOU": "Byu",
        "BLVD": "Blvd",
        "BND": "Bnd",
        "BOT": "Btm",
        "BOULEVARD": "Blvd",
        "BR": "Br",
        "BRDGE": "Brg",
        "BRG": "Brg",
        "BRK": "Brk",
        "BRNCH": "Br",
        "BROOK": "Brk",
        "BROOKS": "Brks",
        "BTM": "Btm",
        "BUILDING": "Bldg",
        "BYP": "Byp",
        "BYPA": "Byp",
        "BYPAS": "Byp",
        "BYPASS": "Byp",
        "BYPS": "Byp",
        "CAMP": "Cp",
        "CANYN": "Cyn",
        "CANYON": "Cyn",
        "CAPE": "Cpe",
        "CAUSEWAY": "Cswy",
        "CAUSWA": "Cswy",
        "CEN": "Ctr",
        "CENT": "Ctr",
        "CENTER": "Ctr",
        "CENTERS": "Ctrs",
        "CENTR": "Ctr",
        "CENTRE": "Ctr",
        "CIR": "Cir",
        "CIRC": "Cir",
        "CIRCL": "Cir",
        "CIRCLE": "Cir",
        "CIRCLES": "Cirs",
        "CLB": "Clb",
        "CLF": "Clf",
        "CLFS": "Clfs",
        "CLIFF": "Clf",
        "CLIFFS": "Clfs",
        "CLUB": "Clb",
        "CMP": "Cp",
        "CNTER": "Ctr",
        "CNTR": "Ctr",
        "CNYN": "Cyn",
        "CORNER": "Cor",
        "CORNERS": "Cors",
        "CORS": "Cors",
        "COURSE": "Crse",
        "COURT": "Ct",
        "COURTS": "Cts",
        "COVE": "Cv",
        "COVES": "Cvs",
        "CP": "Cp",
        "CPE": "Cpe",
        "CRCL": "Cir",
        "CRCLE": "Cir",
        "CRES": "Cres",
        "CREST": "Crst",
        "CRK": "Crk",
        "CROSSING": "Xing",
        "CRSE": "Crse",
        "CRSENT": "Cres",
        "CRSNT": "Cres",
        "CRSSNG": "Xing",
        "CSWY": "Cswy",
        "CT": "Ct",
        "CTR": "Ctr",
        "CTS": "Cts",
        "CURVE": "Curv",
        "CV": "Cv",
        "DALE": "Dl",
        "DAM": "Dm",
        "DIV": "Dv",
        "DIVIDE": "Dv",
        "DL": "Dl",
        "DM": "Dm",
        "DR": "Dr",
        "DRIV": "Dr",
        "DRIVE": "Dr",
        "DRIVES": "Drs",
        "DRV": "Dr",
        "DV": "Dv",
        "DVD": "Dv",
        "EAST": "E",
        "EST": "Est",
        "ESTS": "Ests",
        "EXP": "Expy",
        "EXPR": "Expy",
        "EXPRESS": "Expy",
        "EXPRESSWAY": "Expy",
        "EXPW": "Expy",
        "EXPY": "Expy",
        "EXT": "Ext",
        "EXTENSION": "Ext",
        "EXTENSIONS": "Exts",
        "EXTN": "Ext",
        "EXTNSN": "Ext",
        "EXTS": "Exts",
        "FALL": "Fall",
        "FALLS": "Fls",
        "FERRY": "Fry",
        "FLAT": "Flt",
        "FLATS": "Flts",
        "FLD": "Fld",
        "FLDS": "Flds",
        "FLS": "Fls",
        "FLT": "Flt",
        "FLTS": "Flts",
        "FORD": "Frd",
        "FORDS": "Frds",
        "FORG": "Frg",
        "FORK": "Frk",
        "FORKS": "Frks",
        "FORT": "Ft",
        "FRD": "Frd",
        "FREEWAY": "Fwy",
        "FREEWY": "Fwy",
        "FRG": "Frg",
        "FRK": "Frk",
        "FRKS": "Frks",
        "FRRY": "Fry",
        "FRST": "Frst",
        "FRT": "Ft",
        "FRWAY": "Fwy",
        "FRWY": "Fwy",
        "FRY": "Fry",
        "FT": "Ft",
        "FWY": "Fwy",
        "GDNS": "Gdns",
        "GLEN": "Gln",
        "GLENS": "Glns",
        "GLN": "Gln",
        "GTWAY": "Gtwy",
        "GTWY": "Gtwy",
        "HIGHWAY": "Hwy",
        "HIGHWY": "Hwy",
        "HIWAY": "Hwy",
        "HIWY": "Hwy",
        "HL": "Hl",
        "HLLW": "Holw",
        "HLS": "Hls",
        "HOLLOW": "Holw",
        "HOLLOWS": "Holw",
        "HOLW": "Holw",
        "HOLWS": "Holw",
        "HRBOR": "Hbr",
        "HT": "Hts",
        "HTS": "Hts",
        "HVN": "Hvn",
        "HWAY": "Hwy",
        "HWY": "Hwy",
        "INLET": "Inlt",
        "INLT": "Inlt",
        "IS": "Is",
        "ISLAND": "Is",
        "ISLANDS": "Iss",
        "ISLE": "Isle",
        "ISLES": "Isle",
        "ISLND": "Is",
        "ISLNDS": "Iss",
        "ISS": "Iss",
        "JCT": "Jct",
        "JCTION": "Jct",
        "JCTN": "Jct",
        "JCTNS": "Jcts",
        "JCTS": "Jcts",
        "JUNCTION": "Jct",
        "JUNCTIONS": "Jcts",
        "JUNCTN": "Jct",
        "JUNCTON": "Jct",
        "KEY": "Ky",
        "KEYS": "Kys",
        "KNL": "Knl",
        "KNLS": "Knls",
        "KNOL": "Knl",
        "KNOLL": "Knl",
        "KNOLLS": "Knls",
        "KY": "Ky",
        "KYS": "Kys",
        "LAND": "Land",
        "LANE": "Ln",
        "LCK": "Lck",
        "LCKS": "Lcks",
        "LDG": "Ldg",
        "LDGE": "Ldg",
        "LF": "Lf",
        "LGT": "Lgt",
        "LIGHT": "Lgt",
        "LIGHTS": "Lgts",
        "LK": "Lk",
        "LKS": "Lks",
        "LN": "Ln",
        "LNDG": "Lndg",
        "LNDNG": "Lndg",
        "LOAF": "Lf",
        "LOCK": "Lck",
        "LOCKS": "Lcks",
        "LODG": "Ldg",
        "LOOP": "Loop",
        "LOOPS": "Loop",
        "MALL": "Mall",
        "MANOR": "Mnr",
        "MANORS": "Mnrs",
        "MDW": "Mdws",
        "MDWS": "Mdws",
        "MEWS": "Mews",
        "MILL": "Ml",
        "MILLS": "Mls",
        "MISSN": "Msn",
        "MNR": "Mnr",
        "MNRS": "Mnrs",
        "MNT": "Mt",
        "MNTAIN": "Mtn",
        "MNTN": "Mtn",
        "MNTNS": "Mtns",
        "MOTORWAY": "Mtwy",
        "MOUNTIN": "Mtn",
        "MSSN": "Msn",
        "MT": "Mt",
        "MTIN": "Mtn",
        "MTN": "Mtn",
        "NCK": "Nck",
        "NECK": "Nck",
        "NORTH": "N",
        "NORTHEAST": "Ne",
        "NORTHWEST": "Nw",
        "NUMBER": "#",
        "ORCH": "Orch",
        "ORCHARD": "Orch",
        "ORCHRD": "Orch",
        "OVAL": "Oval",
        "OVERPASS": "Opas",
        "OVL": "Oval",
        "PARK": "Park",
        "PARKS": "Park",
        "PARKWAY": "Pkwy",
        "PARKWAYS": "Pkwy",
        "PARKWY": "Pkwy",
        "PASS": "Pass",
        "PASSAGE": "Psge",
        "PATH": "Path",
        "PATHS": "Path",
        "PIKE": "Pike",
        "PINE": "Pne",
        "PKWAY": "Pkwy",
        "PKWY": "Pkwy",
        "PKWYS": "Pkwy",
        "PKY": "Pkwy",
        "PL": "Pl",
        "PLACE": "Pl",
        "PLAIN": "Pln",
        "PLAINS": "Plns",
        "PLAZA": "Plz",
        "PLN": "Pln",
        "PLNS": "Plns",
        "PLZ": "Plz",
        "PLZA": "Plz",
        "PNES": "Pnes",
        "POINT": "Pt",
        "POINTS": "Pts",
        "PORTS": "Prts",
        "PR": "Pr",
        "PRAIRIE": "Pr",
        "PRK": "Park",
        "PRR": "Pr",
        "PRT": "Prt",
        "PRTS": "Prts",
        "PT": "Pt",
        "PTS": "Pts",
        "RAD": "Radl",
        "RADIAL": "Radl",
        "RADIEL": "Radl",
        "RADL": "Radl",
        "RAMP": "Ramp",
        "RD": "Rd",
        "RDG": "Rdg",
        "RDGE": "Rdg",
        "RDGS": "Rdgs",
        "RDS": "Rds",
        "REST": "Rst",
        "RIDGE": "Rdg",
        "RIDGES": "Rdgs",
        "RIV": "Riv",
        "RIVER": "Riv",
        "RIVR": "Riv",
        "RNCH": "Rnch",
        "RNCHS": "Rnch",
        "ROAD": "Rd",
        "ROADS": "Rds",
        "ROUTE": "Rte",
        "ROW": "Row",
        "RPD": "Rpd",
        "RPDS": "Rpds",
        "RST": "Rst",
        "RUE": "Rue",
        "RUN": "Run",
        "RVR": "Riv",
        "SHL": "Shl",
        "SHLS": "Shls",
        "SHOAL": "Shl",
        "SHOALS": "Shls",
        "SHR": "Shr",
        "SHRS": "Shrs",
        "SKYWAY": "Skwy",
        "SMT": "Smt",
        "SOUTH": "S",
        "SOUTHEAST": "Se",
        "SOUTHWEST": "Sw",
        "SPUR": "Spur",
        "SPURS": "Spur",
        "SQ": "Sq",
        "SQR": "Sq",
        "SQRE": "Sq",
        "SQRS": "Sqs",
        "SQU": "Sq",
        "SQUARE": "Sq",
        "SQUARES": "Sqs",
        "ST": "St",
        "STA": "Sta",
        "STATION": "Sta",
        "STATN": "Sta",
        "STN": "Sta",
        "STR": "St",
        "STRA": "Stra",
        "STRAV": "Stra",
        "STRAVEN": "Stra",
        "STRAVENUE": "Stra",
        "STRAVN": "Stra",
        "STREAM": "Strm",
        "STREET": "St",
        "STREETS": "Sts",
        "STREME": "Strm",
        "STRM": "Strm",
        "STRT": "St",
        "STRVN": "Stra",
        "STRVNUE": "Stra",
        "TER": "Ter",
        "TERR": "Ter",
        "TERRACE": "Ter",
        "THROUGHWAY": "Trwy",
        "TRACE": "Trce",
        "TRACES": "Trce",
        "TRACK": "Trak",
        "TRACKS": "Trak",
        "TRAFFICWAY": "Trfy",
        "TRAIL": "Trl",
        "TRAILER": "Trlr",
        "TRAILS": "Trl",
        "TRAK": "Trak",
        "TRCE": "Trce",
        "TRK": "Trak",
        "TRKS": "Trak",
        "TRL": "Trl",
        "TRLR": "Trlr",
        "TRLRS": "Trlr",
        "TRLS": "Trl",
        "TRNPK": "Tpke",
        "TUNEL": "Tunl",
        "TUNL": "Tunl",
        "TUNLS": "Tunl",
        "TUNNEL": "Tunl",
        "TUNNELS": "Tunl",
        "TUNNL": "Tunl",
        "TURNPIKE": "Tpke",
        "TURNPK": "Tpke",
        "UN": "Un",
        "UNDERPASS": "Upas",
        "UNION": "Un",
        "UNIONS": "Uns",
        "VDCT": "Via",
        "VIA": "Via",
        "VIADCT": "Via",
        "VIADUCT": "Via",
        "VIS": "Vis",
        "VIST": "Vis",
        "VISTA": "Vis",
        "VL": "Vl",
        "VLG": "Vlg",
        "VLGS": "Vlgs",
        "VLLY": "Vly",
        "VLY": "Vly",
        "VLYS": "Vlys",
        "VST": "Vis",
        "VSTA": "Vis",
        "VW": "Vw",
        "VWS": "Vws",
        "WALK": "Walk",
        "WALKS": "Walk",
        "WALL": "Wall",
        "WAY": "Way",
        "WAYS": "Ways",
        "WELL": "Wl",
        "WELLS": "Wls",
        "WEST": "W",
        "WLS": "Wls",
        "WY": "Way",
        "XING": "Xing",
    }

    def replace_case_insensitive(match):
        return replacements[match.group().upper()]

    try:
        # Iterate over the dictionary and replace each full name with its abbreviation in the text
        for full in replacements.keys():
            # Use regular expression to make the replacement case-insensitive
            # and ensure word boundaries with \b
            pattern = r"\b" + re.escape(full) + r"\b"
            text = re.sub(pattern, replace_case_insensitive, text, flags=re.IGNORECASE)

        return text

    except Exception as e:
        print(f"{e} occurred")
        return text


def convert_state(text):
    # Dictionary mapping state full names to their two-letter codes
    state_abbreviations = {
        "Alabama": "AL",
        "Alaska": "AK",
        "Arizona": "AZ",
        "Arkansas": "AR",
        "California": "CA",
        "Colorado": "CO",
        "Connecticut": "CT",
        "Delaware": "DE",
        "Florida": "FL",
        "Georgia": "GA",
        "Hawaii": "HI",
        "Idaho": "ID",
        "Illinois": "IL",
        "Indiana": "IN",
        "Iowa": "IA",
        "Kansas": "KS",
        "Kentucky": "KY",
        "Louisiana": "LA",
        "Maine": "ME",
        "Maryland": "MD",
        "Massachusetts": "MA",
        "Michigan": "MI",
        "Minnesota": "MN",
        "Mississippi": "MS",
        "Missouri": "MO",
        "Montana": "MT",
        "Nebraska": "NE",
        "Nevada": "NV",
        "New Hampshire": "NH",
        "New Jersey": "NJ",
        "New Mexico": "NM",
        "New York": "NY",
        "North Carolina": "NC",
        "North Dakota": "ND",
        "Ohio": "OH",
        "Oklahoma": "OK",
        "Oregon": "OR",
        "Pennsylvania": "PA",
        "Rhode Island": "RI",
        "South Carolina": "SC",
        "South Dakota": "SD",
        "Tennessee": "TN",
        "Texas": "TX",
        "Utah": "UT",
        "Vermont": "VT",
        "Virginia": "VA",
        "Washington": "WA",
        "West Virginia": "WV",
        "Wisconsin": "WI",
        "Wyoming": "WY",
    }

    try:
        # Extract the last word (or phrase) in the text for fuzzy matching
        words = text.split()
        last_word = words[-1]

        # Use fuzzy matching to find the closest state name to the last word
        result = process.extractOne(
            last_word, state_abbreviations.keys(), score_cutoff=90
        )

        # Check if result is not None
        if result:
            match, score = result  # Unpack result

            pattern = r"\b{}\b$".format(re.escape(last_word))
            text = re.sub(
                pattern, state_abbreviations[match], text, flags=re.IGNORECASE
            )

        return text

    except Exception as e:
        print(f"{e} occurred")
        return "Error occurred during processing."


if __name__ == "__main__":
    oca_config = TOMLConfig(os.path.join("config_data", "OCA.toml"))

    vtt = VoiceToText(oca_config.get_value("whisper_api_key"))

    while True:
        print(vtt.get_text_from_voice(8))
        input("Press Enter to continue...")
