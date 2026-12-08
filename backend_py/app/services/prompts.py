from __future__ import annotations

NUTRITION_PROMPT_VERSION = "nutrition-v2"


def build_nutrition_prompt(raw_text: str, image_urls: list[str]) -> str:
    """Build nutrition estimation prompt verbatim from Node nutrition-ai.service.ts."""
    image_hint = (
        f"{len(image_urls)} food image(s) attached — analyze all visible items."
        if len(image_urls) > 0
        else "Text description only (no images)."
    )
    lines = [
        "You are a precise nutrition estimation model for a wellness app.",
        "Analyze the provided meal description and/or images to estimate nutritional content.",
        image_hint,
        "For each distinct food item identified, estimate its nutritional values.",
        "Be specific — list ingredients separately if they are clearly distinct items.",
        "Rules:",
        "- Return strict JSON only — no markdown, no code fences, no explanations outside JSON.",
        "- Use confidence range 0.0 to 1.0 (0.0 = very uncertain, 1.0 = very confident).",
        "- Calories must be a positive integer.",
        "- All gram/mg values must be positive numbers rounded to 1 decimal place.",
        "- If a nutrient is unknown, omit it rather than guessing zero.",
        "Required JSON output:",
        "{",
        '  "items": [',
        "    {",
        '      "name": "specific food item name",',
        '      "quantity": number,',
        '      "unit": "g|oz|cup|tbsp|piece|serving",',
        '      "calories": number,',
        '      "proteinG": number,',
        '      "carbsG": number,',
        '      "fatG": number,',
        '      "fiberG": number,',
        '      "sodiumMg": number,',
        '      "sugarG": number,',
        '      "saturatedFatG": number,',
        '      "confidence": number',
        "    }",
        "  ],",
        '  "overallConfidence": number,',
        '  "analysisNote": "optional brief note about estimation quality or assumptions"',
        "}",
        f"User input: {raw_text or 'N/A'}",
    ]
    return "\n".join(lines)
