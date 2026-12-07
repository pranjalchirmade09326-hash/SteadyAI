import { isIP } from 'node:net';

import { env } from '../config/env';

const MAX_IMAGE_BYTES = 10 * 1024 * 1024;
const IMAGE_FETCH_TIMEOUT_MS = 10_000;

function isPrivateOrNonGlobalIpLiteral(host: string): boolean {
  const bare = host.replace(/^\[|\]$/g, '').toLowerCase();
  if (bare === 'localhost') return true;
  const ipVersion = isIP(bare);
  if (ipVersion === 0) return false;
  if (ipVersion === 4) {
    const parts = bare.split('.').map(Number);
    const [a, b] = parts;
    if (a === 0 || a === 10 || a === 127) return true;
    if (a === 169 && b === 254) return true;
    if (a === 172 && b >= 16 && b <= 31) return true;
    if (a === 192 && b === 168) return true;
    if (a === 100 && b >= 64 && b <= 127) return true;
    if (a >= 224) return true;
    return false;
  }
  // IPv6
  if (bare === '::' || bare === '::1') return true;
  if (bare.startsWith('fe80:') || bare.startsWith('fc') || bare.startsWith('fd')) return true;
  if (bare.startsWith('::ffff:')) {
    const mapped = bare.slice('::ffff:'.length);
    return isIP(mapped) ? isPrivateOrNonGlobalIpLiteral(mapped) : true;
  }
  return false;
}

export function validateAllowedImageUrl(rawUrl: string): string {
  if (typeof rawUrl !== 'string' || !rawUrl.trim()) {
    throw new Error('Image URL must be a non-empty string');
  }

  let parsed: URL;
  try {
    parsed = new URL(rawUrl.trim());
  } catch {
    throw new Error('Invalid image URL');
  }

  if (parsed.protocol !== 'https:') {
    throw new Error('Image URL must use https');
  }

  if (parsed.username || parsed.password) {
    throw new Error('Image URL must not contain credentials');
  }

  if (isPrivateOrNonGlobalIpLiteral(parsed.hostname)) {
    throw new Error('Image URL host is not allowed');
  }

  // Reject any encoded or raw dot-segment traversal or backslash tricks
  const rawPathPortion = rawUrl.trim().split(/[?#]/)[0];
  const segments = rawPathPortion.split('/');
  for (const segment of segments) {
    let decoded = segment;
    try {
      decoded = decodeURIComponent(segment);
    } catch {
      throw new Error('Invalid image URL encoding');
    }
    if (
      segment === '..' ||
      segment === '.' ||
      decoded === '..' ||
      decoded === '.' ||
      decoded.includes('\\') ||
      decoded.includes('\0') ||
      (segment !== decoded && decoded.includes('/'))
    ) {
      throw new Error('Image URL path traversal is not allowed');
    }
  }

  const supabaseBaseRaw = env.SUPABASE_URL.trim().replace(/\/+$/, '');
  const bucket = env.SUPABASE_STORAGE_BUCKET.trim().replace(/^\/+|\/+$/g, '');
  if (!supabaseBaseRaw || !bucket) {
    throw new Error('Image URL host is not allowed');
  }

  let supabaseBase: URL;
  try {
    supabaseBase = new URL(supabaseBaseRaw);
  } catch {
    throw new Error('Image URL host is not allowed');
  }

  if (supabaseBase.protocol !== 'https:' || parsed.origin !== supabaseBase.origin) {
    throw new Error('Image URL host is not allowed');
  }

  const basePath = supabaseBase.pathname.replace(/\/+$/, '');
  const requiredPrefix = `${basePath}/storage/v1/object/public/${bucket}/`;
  if (!parsed.pathname.startsWith(requiredPrefix) || parsed.pathname.length <= requiredPrefix.length) {
    throw new Error('Image URL path is not allowed');
  }

  return parsed.toString();
}

export function validateAllowedImageUrls(imageUrls?: unknown): string[] {
  if (imageUrls === undefined) {
    return [];
  }
  if (!Array.isArray(imageUrls)) {
    throw new Error('imageUrls must be an array');
  }
  return imageUrls.map((url) => {
    if (typeof url !== 'string') {
      throw new Error('Each imageUrl must be a string');
    }
    return validateAllowedImageUrl(url);
  });
}

export interface EstimatedNutritionItem {
  name: string;
  quantity?: number;
  unit?: string;
  calories: number;
  proteinG?: number;
  carbsG?: number;
  fatG?: number;
  confidence?: number;
}

export interface NutritionEstimationResult {
  items: EstimatedNutritionItem[];
  modelName: string;
  provider: 'gemini' | 'groq' | 'heuristic';
  confidence: number;
  rawResponse: unknown;
  promptVersion: string;
}

function clampConfidence(value?: number): number | undefined {
  if (value === undefined) {
    return undefined;
  }
  if (value < 0) {
    return 0;
  }
  if (value > 1) {
    return 1;
  }
  return value;
}

function normalizeItems(items: unknown): EstimatedNutritionItem[] {
  if (!Array.isArray(items)) {
    return [];
  }

  const normalized: EstimatedNutritionItem[] = [];

  for (const item of items) {
    if (!item || typeof item !== 'object') {
      continue;
    }

    const source = item as Record<string, unknown>;
    const name = typeof source.name === 'string' ? source.name.trim() : '';
    const calories = Number(source.calories);

    if (!name || Number.isNaN(calories)) {
      continue;
    }

    normalized.push({
      name,
      quantity: typeof source.quantity === 'number' ? source.quantity : undefined,
      unit: typeof source.unit === 'string' ? source.unit : undefined,
      calories: Math.max(0, Math.round(calories)),
      proteinG: typeof source.proteinG === 'number' ? source.proteinG : undefined,
      carbsG: typeof source.carbsG === 'number' ? source.carbsG : undefined,
      fatG: typeof source.fatG === 'number' ? source.fatG : undefined,
      // Extended micronutrients from enhanced prompt (nutrition-v2)
      ...(typeof source.fiberG === 'number' ? { fiberG: source.fiberG } : {}),
      ...(typeof source.sodiumMg === 'number' ? { sodiumMg: source.sodiumMg } : {}),
      ...(typeof source.sugarG === 'number' ? { sugarG: source.sugarG } : {}),
      ...(typeof source.saturatedFatG === 'number' ? { saturatedFatG: source.saturatedFatG } : {}),
      confidence: clampConfidence(typeof source.confidence === 'number' ? source.confidence : undefined)
    });
  }

  return normalized;
}

function extractJsonObject(text: string): unknown {
  const trimmed = text.trim();
  try {
    return JSON.parse(trimmed);
  } catch {
    const start = trimmed.indexOf('{');
    const end = trimmed.lastIndexOf('}');
    if (start >= 0 && end > start) {
      return JSON.parse(trimmed.slice(start, end + 1));
    }
    throw new Error('Model output is not valid JSON');
  }
}

async function readResponseBytesWithLimit(response: Response, maxBytes: number): Promise<Buffer> {
  const contentLengthHeader = response.headers.get('content-length');
  if (contentLengthHeader !== null) {
    const declaredLength = Number(contentLengthHeader);
    if (Number.isFinite(declaredLength) && declaredLength > maxBytes) {
      throw new Error('Image exceeds maximum allowed size of 10 MB');
    }
  }

  if (!response.body) {
    const arrayBuffer = await response.arrayBuffer();
    if (arrayBuffer.byteLength > maxBytes) {
      throw new Error('Image exceeds maximum allowed size of 10 MB');
    }
    return Buffer.from(arrayBuffer);
  }

  const reader = response.body.getReader();
  const chunks: Buffer[] = [];
  let totalBytes = 0;

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      if (value) {
        totalBytes += value.byteLength;
        if (totalBytes > maxBytes) {
          await reader.cancel().catch(() => undefined);
          throw new Error('Image exceeds maximum allowed size of 10 MB');
        }
        chunks.push(Buffer.from(value));
      }
    }
  } finally {
    reader.releaseLock();
  }

  return Buffer.concat(chunks, totalBytes);
}

async function fetchImageInlineData(imageUrl: string): Promise<{ mimeType: string; data: string }> {
  const safeUrl = validateAllowedImageUrl(imageUrl);
  const response = await fetch(safeUrl, {
    method: 'GET',
    redirect: 'error',
    signal: AbortSignal.timeout(IMAGE_FETCH_TIMEOUT_MS)
  });

  if (response.status >= 300 && response.status < 400) {
    throw new Error('Image URL redirects are not allowed');
  }

  if (!response.ok) {
    throw new Error(`Failed to fetch image from URL: ${safeUrl}`);
  }

  const rawContentType = response.headers.get('content-type');
  const mimeType = rawContentType ? rawContentType.split(';')[0].trim().toLowerCase() : 'image/jpeg';
  if (!mimeType.startsWith('image/')) {
    throw new Error('Image URL did not return an image content-type');
  }

  const buffer = await readResponseBytesWithLimit(response, MAX_IMAGE_BYTES);
  const data = buffer.toString('base64');

  return { mimeType, data };
}

function buildPrompt(rawText: string, imageUrls: string[]): string {
  const imageHint = imageUrls.length > 0
    ? `${imageUrls.length} food image(s) attached — analyze all visible items.`
    : 'Text description only (no images).';
  return [
    'You are a precise nutrition estimation model for a wellness app.',
    'Analyze the provided meal description and/or images to estimate nutritional content.',
    imageHint,
    'For each distinct food item identified, estimate its nutritional values.',
    'Be specific — list ingredients separately if they are clearly distinct items.',
    'Rules:',
    '- Return strict JSON only — no markdown, no code fences, no explanations outside JSON.',
    '- Use confidence range 0.0 to 1.0 (0.0 = very uncertain, 1.0 = very confident).',
    '- Calories must be a positive integer.',
    '- All gram/mg values must be positive numbers rounded to 1 decimal place.',
    '- If a nutrient is unknown, omit it rather than guessing zero.',
    'Required JSON output:',
    '{',
    '  "items": [',
    '    {',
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
    '    }',
    '  ],',
    '  "overallConfidence": number,',
    '  "analysisNote": "optional brief note about estimation quality or assumptions"',
    '}',
    `User input: ${rawText || 'N/A'}`
  ].join('\n');
}


async function estimateWithGemini(rawText: string, imageUrls: string[]): Promise<NutritionEstimationResult> {
  if (!env.GEMINI_API_KEY) {
    throw new Error('GEMINI_API_KEY is required for Gemini provider');
  }

  const prompt = buildPrompt(rawText, imageUrls);
  const parts: Array<Record<string, unknown>> = [{ text: prompt }];

  for (const imageUrl of imageUrls) {
    const inlineData = await fetchImageInlineData(imageUrl);
    parts.push({ inline_data: inlineData });
  }

  const response = await fetch(
    `https://generativelanguage.googleapis.com/v1beta/models/${env.GEMINI_MODEL}:generateContent?key=${env.GEMINI_API_KEY}`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        contents: [{ role: 'user', parts }],
        generationConfig: {
          responseMimeType: 'application/json',
          temperature: 0.2
        }
      })
    }
  );

  if (!response.ok) {
    const body = await response.text();
    throw new Error(`Gemini API error: ${response.status} ${body}`);
  }

  const raw = (await response.json()) as Record<string, unknown>;
  const candidates = raw.candidates as Array<Record<string, unknown>> | undefined;
  const content = candidates?.[0]?.content as Record<string, unknown> | undefined;
  const modelParts = content?.parts as Array<Record<string, unknown>> | undefined;
  const outputText = typeof modelParts?.[0]?.text === 'string' ? (modelParts[0].text as string) : '{}';
  const parsed = extractJsonObject(outputText) as Record<string, unknown>;
  const items = normalizeItems(parsed.items);
  const overallConfidence = clampConfidence(typeof parsed.overallConfidence === 'number' ? parsed.overallConfidence : 0.5) ?? 0.5;

  return {
    items,
    modelName: env.GEMINI_MODEL,
    provider: 'gemini',
    confidence: overallConfidence,
    rawResponse: raw,
    promptVersion: 'nutrition-v2'
  };
}

async function estimateWithGroq(rawText: string, imageUrls: string[]): Promise<NutritionEstimationResult> {
  if (!env.GROQ_API_KEY) {
    throw new Error('GROQ_API_KEY is required for Groq provider');
  }

  const validatedUrls = validateAllowedImageUrls(imageUrls);
  const prompt = buildPrompt(rawText, validatedUrls);
  const content: Array<Record<string, unknown>> = [{ type: 'text', text: prompt }];

  for (const imageUrl of validatedUrls) {
    content.push({
      type: 'image_url',
      image_url: {
        url: imageUrl
      }
    });
  }

  const response = await fetch('https://api.groq.com/openai/v1/chat/completions', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${env.GROQ_API_KEY}`
    },
    body: JSON.stringify({
      model: env.GROQ_MODEL,
      temperature: 0.2,
      response_format: { type: 'json_object' },
      messages: [{ role: 'user', content }]
    })
  });

  if (!response.ok) {
    const body = await response.text();
    throw new Error(`Groq API error: ${response.status} ${body}`);
  }

  const raw = (await response.json()) as Record<string, unknown>;
  const choices = raw.choices as Array<Record<string, unknown>> | undefined;
  const message = choices?.[0]?.message as Record<string, unknown> | undefined;
  const outputText = typeof message?.content === 'string' ? (message.content as string) : '{}';
  const parsed = extractJsonObject(outputText) as Record<string, unknown>;
  const items = normalizeItems(parsed.items);
  const overallConfidence = clampConfidence(typeof parsed.overallConfidence === 'number' ? parsed.overallConfidence : 0.5) ?? 0.5;

  return {
    items,
    modelName: env.GROQ_MODEL,
    provider: 'groq',
    confidence: overallConfidence,
    rawResponse: raw,
    promptVersion: 'nutrition-v2'
  };
}

function estimateWithHeuristics(rawText: string): NutritionEstimationResult {
  const normalized = rawText.trim().toLowerCase();

  if (!normalized) {
    return {
      items: [],
      modelName: 'heuristic-fallback',
      provider: 'heuristic',
      confidence: 0,
      rawResponse: { source: 'heuristic', reason: 'empty-input' },
      promptVersion: 'nutrition-v1'
    };
  }

  const heuristics: Array<{ keyword: string; calories: number; proteinG: number; carbsG: number; fatG: number }> = [
    { keyword: 'rice', calories: 200, proteinG: 4, carbsG: 45, fatG: 1 },
    { keyword: 'chicken', calories: 250, proteinG: 35, carbsG: 0, fatG: 10 },
    { keyword: 'egg', calories: 78, proteinG: 6, carbsG: 1, fatG: 5 },
    { keyword: 'banana', calories: 105, proteinG: 1, carbsG: 27, fatG: 0.4 },
    { keyword: 'apple', calories: 95, proteinG: 0.5, carbsG: 25, fatG: 0.3 },
    { keyword: 'salad', calories: 120, proteinG: 3, carbsG: 10, fatG: 8 }
  ];

  const matches = heuristics.filter((item) => normalized.includes(item.keyword));

  if (matches.length === 0) {
    return {
      items: [
        {
          name: rawText.slice(0, 120),
          calories: 250,
          proteinG: 10,
          carbsG: 30,
          fatG: 8,
          confidence: 0.35
        }
      ],
      modelName: 'heuristic-fallback',
      provider: 'heuristic',
      confidence: 0.35,
      rawResponse: { source: 'heuristic', matched: false },
      promptVersion: 'nutrition-v1'
    };
  }

  return {
    items: matches.map((item) => ({
      name: item.keyword,
      calories: item.calories,
      proteinG: item.proteinG,
      carbsG: item.carbsG,
      fatG: item.fatG,
      confidence: 0.6
    })),
    modelName: 'heuristic-fallback',
    provider: 'heuristic',
    confidence: 0.6,
    rawResponse: { source: 'heuristic', matched: true, count: matches.length },
    promptVersion: 'nutrition-v1'
  };
}

export async function estimateNutrition(rawText: string, imageUrls: string[] = []): Promise<NutritionEstimationResult> {
  try {
    if (env.NUTRITION_AI_PROVIDER === 'groq') {
      return await estimateWithGroq(rawText, imageUrls);
    }
    return await estimateWithGemini(rawText, imageUrls);
  } catch (error) {
    const fallback = estimateWithHeuristics(rawText);
    return {
      ...fallback,
      rawResponse: {
        ...((fallback.rawResponse as Record<string, unknown>) ?? {}),
        providerError: error instanceof Error ? error.message : 'unknown-error'
      }
    };
  }
}
