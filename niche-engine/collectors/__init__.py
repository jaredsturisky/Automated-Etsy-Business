"""Collectors package — each module returns niche candidates in the shared schema.

Shared candidate schema (dict):
    {"source": str, "phrase": str, "occasion": str, "date": "YYYY-MM-DD"}

Collectors must NEVER raise fatally — on failure they log and return [] so one
dead source can't kill the run.
"""