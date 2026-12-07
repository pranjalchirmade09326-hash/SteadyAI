import { randomBytes } from 'crypto';
import dotenv from 'dotenv';

dotenv.config();

type NodeEnv = 'development' | 'test' | 'production';

interface AppEnv {
  NODE_ENV: NodeEnv;
  PORT: number;
  HOST: string;
  DATABASE_URL: string;
  DIRECT_URL: string;
  GOOGLE_CLIENT_ID: string;
  GOOGLE_CLIENT_SECRET: string;
  JWT_SECRET: string;
  // Kept for apps-mcp MCP OAuth flow only — not used for user authentication
  SUPABASE_URL: string;
  SUPABASE_PUBLISHABLE_KEY: string;
  SUPABASE_SERVICE_ROLE_KEY: string;
  SUPABASE_STORAGE_BUCKET: string;
  NUTRITION_AI_PROVIDER: 'gemini' | 'groq';
  LLM_PROVIDER: 'openai' | 'gemini' | 'groq';
  LLM_TIMEOUT_MS: number;
  OPENAI_API_KEY: string;
  OPENAI_MODEL: string;
  GEMINI_API_KEY: string;
  GEMINI_MODEL: string;
  GROQ_API_KEY: string;
  GROQ_MODEL: string;
  APPS_MCP_API_KEY: string;
  PUBLIC_BASE_URL: string;
  OPENAI_APPS_CHALLENGE_TOKEN: string;
  CORS_ORIGINS: string[];
}

function getNodeEnv(value: string | undefined): NodeEnv {
  if (value === 'test' || value === 'production') {
    return value;
  }
  return 'development';
}

function getPort(value: string | undefined): number {
  const parsed = Number(value ?? '3000');
  if (Number.isNaN(parsed) || parsed <= 0) {
    throw new Error('PORT must be a positive number');
  }
  return parsed;
}

function getPositiveNumber(value: string | undefined, fallback: number): number {
  const parsed = Number(value ?? fallback);
  if (Number.isNaN(parsed) || parsed <= 0) {
    return fallback;
  }
  return parsed;
}

function parseCorsOrigins(value: string | undefined, nodeEnv: NodeEnv): string[] {
  if (value !== undefined) {
    return value
      .split(',')
      .map((origin) => origin.trim().replace(/\/+$/, ''))
      .filter((origin) => origin.length > 0 && origin !== '*');
  }
  return nodeEnv === 'production' ? [] : ['http://localhost:3001', 'http://127.0.0.1:3001'];
}

const nodeEnv = getNodeEnv(process.env.NODE_ENV);
const databaseUrl = (process.env.DATABASE_URL ?? '').trim();
const rawJwtSecret = (process.env.JWT_SECRET ?? '').trim();

if (nodeEnv === 'production') {
  if (rawJwtSecret.length < 32) {
    throw new Error('JWT_SECRET must be at least 32 characters in production');
  }
  if (!databaseUrl) {
    throw new Error('DATABASE_URL must be non-empty in production');
  }
}

const jwtSecret = rawJwtSecret || randomBytes(32).toString('hex');

export const env: AppEnv = {
  NODE_ENV: nodeEnv,
  PORT: getPort(process.env.PORT),
  HOST: process.env.HOST ?? '0.0.0.0',
  DATABASE_URL: databaseUrl,
  DIRECT_URL: process.env.DIRECT_URL ?? '',
  GOOGLE_CLIENT_ID: process.env.GOOGLE_CLIENT_ID ?? '',
  GOOGLE_CLIENT_SECRET: process.env.GOOGLE_CLIENT_SECRET ?? '',
  JWT_SECRET: jwtSecret,
  // apps-mcp MCP OAuth flow (not user auth)
  SUPABASE_URL: process.env.SUPABASE_URL ?? '',
  SUPABASE_PUBLISHABLE_KEY: process.env.SUPABASE_PUBLISHABLE_KEY ?? '',
  SUPABASE_SERVICE_ROLE_KEY: process.env.SUPABASE_SERVICE_ROLE_KEY ?? '',
  SUPABASE_STORAGE_BUCKET: process.env.SUPABASE_STORAGE_BUCKET ?? 'nutrition-images',
  NUTRITION_AI_PROVIDER: process.env.NUTRITION_AI_PROVIDER === 'groq' ? 'groq' : 'gemini',
  LLM_PROVIDER:
    process.env.LLM_PROVIDER === 'openai' || process.env.LLM_PROVIDER === 'groq' ? process.env.LLM_PROVIDER : 'gemini',
  LLM_TIMEOUT_MS: getPositiveNumber(process.env.LLM_TIMEOUT_MS, 15000),
  OPENAI_API_KEY: process.env.OPENAI_API_KEY ?? '',
  OPENAI_MODEL: process.env.OPENAI_MODEL ?? 'gpt-4.1-mini',
  GEMINI_API_KEY: process.env.GEMINI_API_KEY ?? '',
  GEMINI_MODEL: process.env.GEMINI_MODEL ?? 'gemini-2.0-flash',
  GROQ_API_KEY: process.env.GROQ_API_KEY ?? '',
  GROQ_MODEL: process.env.GROQ_MODEL ?? 'llama-3.3-70b-versatile',
  APPS_MCP_API_KEY: process.env.APPS_MCP_API_KEY ?? '',
  PUBLIC_BASE_URL: process.env.PUBLIC_BASE_URL ?? '',
  OPENAI_APPS_CHALLENGE_TOKEN: process.env.OPENAI_APPS_CHALLENGE_TOKEN ?? '',
  CORS_ORIGINS: parseCorsOrigins(process.env.CORS_ORIGINS, nodeEnv)
};
