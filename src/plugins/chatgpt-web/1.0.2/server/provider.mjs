// Pure metadata transformations. Message text, account information and attachments
// stay in the desktop service that owns sign-in, drafts and streaming.
const record = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const text = value => typeof value === 'string' && value.trim().length > 0 && value.length <= 512;
const effort = value => typeof value === 'string' && /^[a-z][a-z0-9_-]{0,63}$/.test(value);

function modelMenu(data) {
  if (!Array.isArray(data.models) || !Array.isArray(data.versions)) throw new Error();
  const routes = new Map(data.models.filter(m => record(m) && text(m.slug)).map(m => [m.slug, m]));
  const models = [];
  // Only version families belong in the picker. Internal model slugs are routes.
  for (const family of data.versions) {
    if (!record(family) || !text(family.id) || family.enabled === false || family.disabled === true
        || !Array.isArray(family.intelligence_presets) || models.some(m => m.id === family.id)) continue;
    const title = [family.display_text_for_intelligence, family.display_text, family.display_text_full].find(text);
    if (!title) continue;
    const number = /^(?:GPT-)?(\d+(?:\.\d+)*)(?=\s|$)/i.exec(title.trim())?.[1];
    const presets = [];
    for (const preset of family.intelligence_presets) {
      if (!record(preset) || (preset.preset_type !== undefined && preset.preset_type !== 'available') || preset.disabled === true) continue;
      const id = Number.isSafeInteger(preset.id) ? String(preset.id) : preset.id;
      const route = routes.get(preset.model_slug);
      const name = [preset.selected_display_title, preset.title].find(text);
      if (!text(id) || !route || !name || presets.some(p => p.id === id)) continue;
      const thinkingEffort = preset.thinking_effort ?? undefined;
      if (thinkingEffort !== undefined && (!effort(thinkingEffort) || route.configurable_thinking_effort !== true
          || !Array.isArray(route.thinking_efforts) || !route.thinking_efforts.some(e => e?.thinking_effort === thinkingEffort))) continue;
      const label = /^(\d+(?:\.\d+)*)\s+(\S.*)$/.exec(name.trim());
      presets.push({ id, label: label && label[1] === number ? label[2] : name,
        model: route.slug, thinkingEffort, isPro: preset.lane === 'pro' });
    }
    if (!presets.length) continue;
    const slugs = Array.isArray(family.slugs) ? family.slugs.filter(slug => routes.has(slug)) : [];
    const modelIds = [...new Set([...slugs, ...presets.map(p => p.model)])];
    models.push({ id: family.id, title, modelIds, presets,
      defaultPreset: (presets.find(p => p.model === data.default_model_slug) ?? presets[0]).id });
  }
  if (!models.length) throw new Error();
  return { models, defaultModel: (models.find(m => m.modelIds.includes(data.default_model_slug)) ?? models[0]).id };
}

export function project(request) {
  if (!record(request) || Object.keys(request).length !== 3 || request.version !== 1 || !record(request.data)) throw new Error();
  const { operation, data } = request;
  if (operation === 'describe') return { apiVersion: 1, sources: ['chatgpt', 'chatgpt-native'], draftModels: 'chatgpt' };
  if (operation === 'models') return modelMenu(data);
  const native = data.source === 'chatgpt-native';
  if (!native && data.source !== 'chatgpt') throw new Error();
  switch (operation) {
    case 'catalog': {
      if (!['recent', 'active', 'archived'].includes(data.visibility)) throw new Error();
      const limit = native ? 20 : 50;
      const filters = native
        ? { exclude_conversation_origin: 'tpp', expand: 'false', is_archived: 'false', is_starred: 'false', limit: String(limit), order: 'updated' }
        : { limit: String(limit), order: 'updated', hide_snorlax: 'false' };
      if (data.visibility !== 'recent') {
        filters.is_archived = String(data.visibility === 'archived');
        delete filters.is_starred;
      }
      return { limit, filters };
    }
    case 'history':
      return { format: native ? 'messages' : 'graph' };
    case 'reply':
      if (!text(data.model) || typeof data.inProject !== 'boolean' || (data.thinkingEffort !== undefined && !effort(data.thinkingEffort))) throw new Error();
      return { model: data.model, thinking_effort: data.thinkingEffort, action: 'next',
        mode: data.inProject ? 'gizmo_interaction' : 'primary_assistant', supports_buffering: true };
    default: throw new Error();
  }
}
