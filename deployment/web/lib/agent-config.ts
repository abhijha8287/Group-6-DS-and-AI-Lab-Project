export type Engine = 'cascade' | 'realtime';
export type Voice = 'alloy' | 'coral' | 'sage';
export type AgentConfig = {
  id: string;
  name: string;
  businessName: string;
  instructions: string;
  greeting: string;
  knowledge: string;
  voice: Voice;
  language: 'en';
};

export const DEFAULT_AGENT: AgentConfig = {
  id: 'welcome-agent',
  name: 'Front desk assistant',
  businessName: '',
  instructions: 'Be warm, concise, and helpful. Ask one question at a time. Answer from the business information provided. If you are unsure, say so and offer to connect the caller with our team. Never promise an action you cannot perform.',
  greeting: 'Hi! You’re speaking with our AI assistant. How can I help you today?',
  knowledge: '',
  voice: 'alloy',
  language: 'en',
};

export const ENGINES = {
  cascade: { label: 'Single-agent cascade', short: 'Cascade', description: 'Speech to text, one reasoning model, then a voice response.', model: 'GPT-4o mini', path: ['Whisper', 'GPT-4o mini', 'Text to speech'] },
  realtime: { label: 'GPT Realtime', short: 'Realtime', description: 'A single speech-to-speech model for a natural conversation.', model: 'GPT Realtime', path: ['Audio in', 'GPT Realtime', 'Audio out'] },
} as const;

const LIMITS = { id: 80, name: 120, businessName: 160, instructions: 8000, greeting: 1000, knowledge: 20000 } as const;

export function parseAgent(value: unknown): AgentConfig {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('Expected an agent configuration.');
  const obj = value as Record<string, unknown>;
  const allowed = [...Object.keys(LIMITS), 'voice', 'language'];
  if (Object.keys(obj).some(key => !allowed.includes(key))) throw new Error('Unexpected agent configuration field.');
  for (const [key, max] of Object.entries(LIMITS)) {
    if (typeof obj[key] !== 'string' || Array.from(obj[key] as string).length > max) throw new Error(`${key} must be text of at most ${max} characters.`);
  }
  if (!(obj.id as string).trim() || !(obj.name as string).trim()) throw new Error('Give your agent a name.');
  if (!['alloy', 'coral', 'sage'].includes(obj.voice as string) || obj.language !== 'en') throw new Error('Choose a supported voice and language.');
  return { id: obj.id as string, name: obj.name as string, businessName: obj.businessName as string,
    instructions: obj.instructions as string, greeting: obj.greeting as string, knowledge: obj.knowledge as string,
    voice: obj.voice as Voice, language: 'en' };
}

export function dispatchMetadata(agent: AgentConfig, mode: Engine) {
  const parsed = parseAgent(agent);
  if (!['cascade', 'realtime'].includes(mode)) throw new Error('Choose a supported voice engine.');
  if (!parsed.businessName.trim()) throw new Error('Add your business name before starting a call.');
  if (!parsed.knowledge.trim()) throw new Error('Add business information before starting a call.');
  if (mode === 'cascade' && parsed.voice !== 'alloy') throw new Error('The cascade engine currently supports the Alloy voice.');
  const { id: _id, ...workerAgent } = parsed;
  const metadata = { version: 1, mode, agent: workerAgent, maxDurationSeconds: 180 };
  if (new TextEncoder().encode(JSON.stringify(metadata)).length > 30 * 1024) throw new Error('Your agent configuration is too large for a voice session.');
  return metadata;
}

export function parseDrafts(value: unknown): AgentConfig[] {
  if (!Array.isArray(value) || value.length < 1 || value.length > 20) throw new Error('Expected 1–20 saved agents.');
  const agents = value.map(parseAgent);
  if (new Set(agents.map(agent => agent.id)).size !== agents.length) throw new Error('Saved agents have duplicate IDs.');
  return agents;
}
