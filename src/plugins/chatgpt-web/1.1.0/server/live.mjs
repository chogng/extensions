// The host observes a user-approved tab. No page contents or messages
// are passed to this process through the live tool.
export const liveTool = {
  name: 'chat_session',
  description: 'Declare how Ash can sync a visible ChatGPT Web tab.',
  inputSchema: {
    type: 'object', required: ['action'], additionalProperties: false,
    properties: { action: { type: 'string', enum: ['list'] } },
  },
  _meta: { ui: { visibility: ['app'] } },
};

export function live(input) {
  if (input?.action !== 'list' || Object.keys(input).length !== 1) throw new Error('Expected list');
  return {
    sessions: [],
    browser: {
      version: 1,
      origin: 'https://chatgpt.com',
      project: '/g/g-p-{project}/project',
      sessions: ['/c/{session}', '/g/{project}/c/{session}'],
      selectors: {
        identity: '[data-testid="accounts-profile-button"],[data-testid="profile-button"]',
        signedOut: '[data-testid="login-button"]',
        navigation: 'nav,aside,#stage-slideover-sidebar,[data-testid="sidebar"]',
        collection: 'main',
        user: 'main [data-message-author-role="user"]',
        assistant: 'main [data-message-author-role="assistant"]',
        userText: '.whitespace-pre-wrap',
        assistantText: '.markdown',
        editor: '#prompt-textarea',
        submit: 'button[data-testid="send-button"]',
        stop: 'button[data-testid="stop-button"]',
        busy: 'button[data-testid="stop-button"],main .result-streaming',
      },
    },
  };
}
