"use strict";
// @ts-nocheck
const typeLabels = {
    plugin: 'Plugin',
    skill: 'Skill',
    mcp: 'MCP',
    language: 'Language',
    editor: 'Editor',
    theme: 'Theme',
    localization: 'Localization'
};
const escapeHtml = (value) => String(value ?? '').replace(/[&<>"']/g, (character) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;'
}[character]));
const renderSourceBadge = (packageData) => {
    const sourceLabel = packageData.source === 'official' ? 'Official' : 'Third party';
    if (packageData.source === 'thirdParty' && packageData.externalUrl) {
        return `<a class="source-badge source-link" href="${escapeHtml(packageData.externalUrl)}" target="_blank" rel="noopener noreferrer" data-i18n="source-thirdParty">${sourceLabel}</a>`;
    }
    return `<span class="source-badge" data-i18n="source-${escapeHtml(packageData.source)}">${sourceLabel}</span>`;
};
const renderIcon = (packageData) => {
    const brand = packageData.iconUrl
        ? `<img class="brand-logo" src="${escapeHtml(packageData.iconUrl)}" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer" onerror="this.parentElement.classList.remove('has-brand');this.remove()">`
        : '';
    const brandClass = packageData.iconUrl ? ' has-brand' : '';
    return `<span class="package-icon${brandClass} icon-${escapeHtml(packageData.packageType)}" aria-hidden="true"><span class="icon-fallback">${escapeHtml(packageData.iconInitials)}</span>${brand}<i></i></span>`;
};
const renderCard = (element, packageData) => {
    const targets = packageData.uiTargets;
    const uiTarget = targets?.includes('ide') && targets.includes('agents') ? 'shared' : targets?.includes('ide') ? 'ide' : targets?.includes('agents') ? 'agents' : 'unknown';
    const uiTargetId = `ui-target-${packageData.id.replace('/', '-')}-${packageData.version}`;
    const uiTargetLabels = { ide: 'IDE', agents: 'Agent Window', shared: 'IDE and Agent Window', unknown: 'Not declared' };
    const hidden = packageData.showDownloadCount ? '' : ' hidden';
    const languageSummary = packageData.languageCount
        ? `<span data-language-count="${packageData.languageCount}">${packageData.languageCount} language${packageData.languageCount === 1 ? '' : 's'}</span>`
        : '';
    const capabilityLabel = packageData.capabilityCount === 1 ? 'capability' : 'capabilities';
    const typeLabel = typeLabels[packageData.packageType] || packageData.packageType;
    element.className = 'package-card';
    element.setAttribute('role', 'article');
    element.setAttribute('data-package', '');
    element.dataset.packageId = packageData.id;
    element.dataset.packageVersion = packageData.version;
    element.dataset.packageCapabilities = packageData.capabilitySummary;
    element.dataset.type = packageData.packageType;
    element.dataset.source = packageData.source;
    element.dataset.search = packageData.searchText;
    element.dataset.releaseTag = packageData.releaseTag;
    element.dataset.releaseAsset = packageData.releaseAsset;
    element.innerHTML = `
  <div class="card-main" data-open-package role="button" tabindex="0" aria-haspopup="dialog" aria-expanded="false" aria-controls="package-modal" aria-label="View package details" aria-describedby="${escapeHtml(uiTargetId)}" data-i18n-aria="openPackage">
    <div class="card-topline">
      <span class="type-badge type-${escapeHtml(packageData.packageType)}" data-i18n="type-${escapeHtml(packageData.packageType)}">${typeLabel}</span>
      ${renderSourceBadge(packageData)}
      <span class="source-badge ui-target-badge" id="${escapeHtml(uiTargetId)}" data-i18n="window-${uiTarget}">${uiTargetLabels[uiTarget]}</span>
    </div>
    <div class="package-identity">
      ${renderIcon(packageData)}
      <div class="identity-copy">
        <div class="card-heading">
          <h2>${escapeHtml(packageData.displayName)}</h2>
        </div>
      </div>
    </div>
    <div class="package-facts">
      <span data-capability-count="${packageData.capabilityCount}">${packageData.capabilityCount} ${capabilityLabel}</span>
      ${languageSummary}
      <span class="package-license">${escapeHtml(packageData.license)}</span>
      <span class="download-count" data-download-count${hidden}>— downloads</span>
    </div>
  </div>
  <div class="card-actions">
    <a class="download" data-download-link href="${escapeHtml(packageData.downloadUrl)}"><span data-i18n="downloadZip">Download .zip</span> <span aria-hidden="true">↓</span></a>
    <button class="reset-count" type="button" data-reset-download data-reset-ref="${escapeHtml(packageData.packageReference)}"${hidden} data-i18n="resetCount">Reset count ↗</button>
  </div>`;
};
const packageTypes = [
    { value: 'plugin', label: 'Plugins', i18n: 'filter-plugin' },
    { value: 'skill', label: 'Skills', i18n: 'filter-skill' },
    { value: 'mcp', label: 'MCP servers', i18n: 'filter-mcp' },
    { value: 'language', label: 'Languages', i18n: 'filter-language' },
    { value: 'editor', label: 'Editors', i18n: 'filter-editor' },
    { value: 'theme', label: 'Themes', i18n: 'filter-theme' },
    { value: 'localization', label: 'Localization', i18n: 'filter-localization' }
];
const loadCatalog = async () => {
    const response = await fetch('catalog-data.json');
    if (!response.ok)
        throw new Error(`catalog-data.json responded with ${response.status}`);
    const data = await response.json();
    if (!Array.isArray(data))
        throw new Error('catalog-data.json must contain an array');
    return data;
};
const bootstrap = async () => {
    const packages = await loadCatalog();
    const packageByReference = new Map(packages.map((packageData) => [packageData.packageReference, packageData]));
    const packageGrid = document.querySelector('#package-grid');
    const filterRoot = document.querySelector('#package-filters');
    if (!packageGrid || !filterRoot)
        throw new Error('catalog shell is incomplete');
    document.querySelector('#package-count').textContent = String(packages.length);
    document.querySelector('#official-count').textContent = String(packages.filter((packageData) => packageData.source === 'official').length);
    filterRoot.innerHTML = [
        '<button class="filter is-active" type="button" data-filter="all" aria-pressed="true"><span class="filter-label" data-i18n="filterAll">All</span><span class="filter-count">' + packages.length + '</span></button>',
        ...packageTypes.map((type) => `<button class="filter" type="button" data-filter="${type.value}" aria-pressed="false"><span class="filter-label" data-i18n="${type.i18n}">${type.label}</span><span class="filter-count">${packages.filter((packageData) => packageData.packageType === type.value).length}</span></button>`)
    ].join('');
    class MarketplacePackageCard extends HTMLElement {
        connectedCallback() {
            if (this.dataset.rendered === 'true')
                return;
            const packageData = packageByReference.get(this.dataset.packageReference);
            if (!packageData)
                return;
            renderCard(this, packageData);
            this.dataset.rendered = 'true';
        }
    }
    customElements.define('marketplace-package-card', MarketplacePackageCard);
    packages.forEach((packageData) => {
        const card = document.createElement('marketplace-package-card');
        card.dataset.packageReference = packageData.packageReference;
        packageGrid.append(card);
    });
    const cards = [...document.querySelectorAll('[data-package]')];
    const search = document.querySelector('#package-search');
    const source = document.querySelector('#source-filter');
    const filters = [...document.querySelectorAll('[data-filter]')];
    const count = document.querySelector('#visible-count');
    const empty = document.querySelector('#empty-state');
    const languageSwitch = document.querySelector('#language-switch');
    const languageMenu = document.querySelector('[data-language-menu]');
    const languageOptions = [...languageMenu.querySelectorAll('[data-language-option]')];
    const languageValue = languageSwitch.querySelector('[data-language-label]');
    const themeSwitch = document.querySelector('#theme-switch');
    const themeMenu = document.querySelector('[data-theme-menu]');
    const themeOptions = [...themeMenu.querySelectorAll('[data-theme-option]')];
    const themeValue = themeSwitch.querySelector('[data-theme-label]');
    const resetButtons = [...document.querySelectorAll('[data-reset-download]')];
    const cardOpenTargets = [...document.querySelectorAll('[data-open-package]')];
    const sourceLinks = [...document.querySelectorAll('.source-link')];
    const packageModal = document.querySelector('#package-modal');
    const packageModalClose = document.querySelector('#package-modal-close');
    const packageModalType = document.querySelector('#package-modal-type');
    const packageModalSource = document.querySelector('#package-modal-source');
    const packageModalUiTargets = document.querySelector('#package-modal-ui-targets');
    const packageModalHeading = document.querySelector('#package-modal-heading');
    const packageModalVersion = document.querySelector('#package-modal-version');
    const packageModalDescription = document.querySelector('#package-modal-description');
    const packageModalOverview = document.querySelector('#package-modal-overview');
    const packageModalHomepage = document.querySelector('#package-modal-homepage');
    const packageModalLicense = document.querySelector('#package-modal-license');
    const packageModalCapabilities = document.querySelector('#package-modal-capabilities');
    const packageModalDownload = document.querySelector('#package-modal-download');
    const resetWorkflow = 'https://github.com/chogng/extensions/actions/workflows/publish.yml';
    const translations = {
        en: {
            title: 'Extensions — signed packages for compatible hosts',
            primaryNavigation: 'Primary navigation',
            catalogNavigation: 'Catalog',
            contributeGuide: 'Contribute',
            eyebrow: 'Signed package registry',
            heroLineOne: 'Useful parts,',
            heroLineTwo: 'ready to plug in.',
            heroCopy: 'Browse product integrations, reusable workflows, language tooling, MCP servers, and themes. Every package is validated, versioned, and published with signed metadata.',
            registrySummary: 'Registry summary',
            packageSummary: 'published packages across six capability families',
            officialSummary: 'official packages, with provenance shown on every entry',
            exploreCatalog: 'Explore the catalog',
            searchPlaceholder: 'Search names, descriptions, and capabilities…',
            searchPackages: 'Search packages',
            filterSource: 'Filter by package source',
            allSources: 'All sources',
            'source-official': 'Official',
            'window-ide': 'IDE',
            'window-agents': 'Agent Window',
            'window-shared': 'IDE and Agent Window',
            'window-unknown': 'Not declared',
            'source-thirdParty': 'Third party',
            filterType: 'Filter by package type',
            marketplacePackages: 'Extensions packages',
            emptyState: 'No packages match those filters. Try a broader search.',
            footerCopy: 'Published with independently verifiable TUF metadata. Published versions cannot be overwritten.',
            languageLabel: 'Language',
            languageOptions: 'Language options',
            themeLabel: 'Theme',
            themeOptions: 'Theme options',
            themeSystem: 'System',
            themeLight: 'Light',
            themeDark: 'Dark',
            languageIndex: 'Language index',
            resetDownloads: 'Reset a download count ↗',
            filterAll: 'All',
            'filter-plugin': 'Plugins',
            'filter-skill': 'Skills',
            'filter-mcp': 'MCP servers',
            'filter-language': 'Languages',
            'filter-editor': 'Editors',
            'filter-theme': 'Themes',
            'filter-localization': 'Localization',
            'type-plugin': 'Plugin',
            'type-skill': 'Skill',
            'type-mcp': 'MCP',
            'type-language': 'Language',
            'type-editor': 'Editor',
            'type-theme': 'Theme',
            'type-localization': 'Localization',
            downloadZip: 'Download .zip',
            resetCount: 'Reset count ↗',
            openPackage: 'View package details',
            packageDetails: 'Package details',
            homepage: 'Project homepage ↗',
            licenseLabel: 'License',
            capabilitiesLabel: 'Capabilities',
            closeModalAria: 'Close details'
        },
        zh: {
            title: 'Extensions — 经过签名验证的软件包目录',
            primaryNavigation: '主导航',
            catalogNavigation: '目录',
            contributeGuide: '投稿指南',
            eyebrow: '已签名的软件包目录',
            heroLineOne: '实用能力，',
            heroLineTwo: '即插即用。',
            heroCopy: '浏览产品集成、可复用工作流、语言工具、MCP 服务和主题。每个软件包都经过校验、版本化，并通过签名元数据发布。',
            registrySummary: '目录概览',
            packageSummary: '个已发布软件包，覆盖六类能力',
            officialSummary: '个官方软件包，每个条目均展示来源',
            exploreCatalog: '浏览目录',
            searchPlaceholder: '搜索名称、描述和能力…',
            searchPackages: '搜索软件包',
            filterSource: '按软件包来源筛选',
            allSources: '全部来源',
            'source-official': '官方',
            'window-ide': 'IDE',
            'window-agents': 'Agent Window',
            'window-shared': 'IDE 和 Agent Window',
            'window-unknown': '未声明',
            'source-thirdParty': '第三方',
            filterType: '按软件包类型筛选',
            marketplacePackages: 'Extensions 软件包',
            emptyState: '没有符合当前条件的软件包，请尝试更宽泛的搜索。',
            footerCopy: '使用可独立验证的 TUF 元数据发布；已发布版本不可被其他内容覆盖。',
            languageLabel: '语言',
            languageOptions: '语言选项',
            themeLabel: '主题',
            themeOptions: '主题选项',
            themeSystem: '跟随系统',
            themeLight: '浅色',
            themeDark: '深色',
            languageIndex: '语言索引',
            resetDownloads: '重置下载量 ↗',
            filterAll: '全部',
            'filter-plugin': '插件',
            'filter-skill': '技能',
            'filter-mcp': 'MCP 服务',
            'filter-language': '语言',
            'filter-editor': '编辑器',
            'filter-theme': '主题',
            'filter-localization': '本地化',
            'type-plugin': '插件',
            'type-skill': '技能',
            'type-mcp': 'MCP',
            'type-language': '语言',
            'type-editor': '编辑器',
            'type-theme': '主题',
            'type-localization': '本地化',
            downloadZip: '下载 .zip',
            resetCount: '重置计数 ↗',
            openPackage: '查看软件包详情',
            packageDetails: '软件包详情',
            licenseLabel: '许可证',
            homepage: '项目主页 ↗',
            capabilitiesLabel: '能力',
            closeModalAria: '关闭详情'
        }
    };
    let language = document.documentElement.lang === 'zh' ? 'zh' : 'en';
    let selectedType = 'all';
    let activeCard = null;
    let lastOpenTarget = null;
    const formatNumber = (value) => new Intl.NumberFormat(language === 'zh' ? 'zh-CN' : 'en').format(value);
    const localizeCardCounts = () => {
        cards.forEach((card) => {
            const capability = card.querySelector('[data-capability-count]');
            const capabilityCount = Number(capability.dataset.capabilityCount);
            capability.textContent = language === 'zh'
                ? `${formatNumber(capabilityCount)} 项能力`
                : `${formatNumber(capabilityCount)} ${capabilityCount === 1 ? 'capability' : 'capabilities'}`;
            const languageCountElement = card.querySelector('[data-language-count]');
            if (languageCountElement) {
                const languageCount = Number(languageCountElement.dataset.languageCount);
                languageCountElement.textContent = language === 'zh'
                    ? `${formatNumber(languageCount)} 种语言`
                    : `${formatNumber(languageCount)} ${languageCount === 1 ? 'language' : 'languages'}`;
            }
            const downloads = card.querySelector('[data-download-count]');
            if (downloads.dataset.count) {
                const downloadCount = Number(downloads.dataset.count);
                downloads.textContent = language === 'zh'
                    ? `${formatNumber(downloadCount)} 次下载`
                    : `${formatNumber(downloadCount)} ${downloadCount === 1 ? 'download' : 'downloads'}`;
            }
            else {
                downloads.textContent = language === 'zh' ? '下载量 —' : '— downloads';
            }
        });
    };
    const renderPackageModal = (card) => {
        const type = card.querySelector('.type-badge');
        const sourceBadge = card.querySelector('.source-badge');
        const heading = card.querySelector('.card-heading h2');
        const version = card.dataset.packageVersion || '';
        const { description, overview, externalUrl } = packageByReference.get(card.dataset.packageReference);
        const locale = language === 'zh' ? 'zh-CN' : 'en';
        const license = card.querySelector('.package-license');
        const capabilities = card.dataset.packageCapabilities;
        const download = card.querySelector('[data-download-link]');
        packageModalType.className = type.className;
        packageModalType.textContent = type.textContent;
        packageModalSource.textContent = sourceBadge.textContent;
        const uiTargetsBadge = card.querySelector('.ui-target-badge');
        packageModalUiTargets.textContent = uiTargetsBadge.textContent;
        packageModalUiTargets.dataset.i18n = uiTargetsBadge.dataset.i18n;
        packageModalHeading.textContent = heading.textContent;
        packageModalVersion.textContent = version ? `v${version}` : '';
        packageModalDescription.textContent = typeof description === 'string' ? description : description[locale] ?? description.en;
        packageModalOverview.textContent = overview?.[locale] ?? overview?.en ?? '';
        packageModalOverview.hidden = !overview;
        packageModalHomepage.hidden = !externalUrl;
        if (externalUrl)
            packageModalHomepage.href = externalUrl;
        else
            packageModalHomepage.removeAttribute('href');
        packageModalLicense.textContent = license ? license.textContent : '—';
        packageModalCapabilities.textContent = capabilities || '—';
        packageModalDownload.href = download.href;
    };
    const closePackageModal = () => {
        if (packageModal.open)
            packageModal.close();
    };
    const syncThemeMenu = (theme) => {
        const selectedOption = themeOptions.find((option) => option.dataset.themeValue === theme) || themeOptions[0];
        const selectedTheme = selectedOption.dataset.themeValue;
        themeSwitch.dataset.value = selectedTheme;
        themeValue.textContent = selectedOption.textContent.trim();
        themeOptions.forEach((option) => {
            option.setAttribute('aria-selected', String(option === selectedOption));
        });
    };
    const closeThemeMenu = (restoreFocus = false) => {
        themeMenu.classList.remove('is-open');
        themeSwitch.setAttribute('aria-expanded', 'false');
        if (restoreFocus)
            themeSwitch.focus();
    };
    const openThemeMenu = () => {
        themeMenu.classList.add('is-open');
        themeSwitch.setAttribute('aria-expanded', 'true');
    };
    const setTheme = (nextTheme, persist = true) => {
        const theme = ['system', 'light', 'dark'].includes(nextTheme) ? nextTheme : 'system';
        if (theme === 'system')
            delete document.documentElement.dataset.theme;
        else
            document.documentElement.dataset.theme = theme;
        syncThemeMenu(theme);
        if (persist) {
            try {
                localStorage.setItem('marketplace-theme', theme);
            }
            catch (_) { }
        }
    };
    const focusThemeOption = (index) => {
        themeOptions[(index + themeOptions.length) % themeOptions.length].focus();
    };
    themeSwitch.addEventListener('click', () => {
        if (themeMenu.classList.contains('is-open'))
            closeThemeMenu();
        else
            openThemeMenu();
    });
    themeSwitch.addEventListener('keydown', (event) => {
        if (event.key === 'Escape') {
            event.preventDefault();
            closeThemeMenu(true);
        }
        else if (event.key === 'ArrowDown' || event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            openThemeMenu();
            focusThemeOption(0);
        }
        else if (event.key === 'ArrowUp') {
            event.preventDefault();
            openThemeMenu();
            focusThemeOption(-1);
        }
    });
    themeOptions.forEach((option, index) => {
        option.addEventListener('click', () => {
            setTheme(option.dataset.themeValue);
            closeThemeMenu(true);
        });
        option.addEventListener('keydown', (event) => {
            if (event.key === 'ArrowDown') {
                event.preventDefault();
                focusThemeOption(index + 1);
            }
            else if (event.key === 'ArrowUp') {
                event.preventDefault();
                focusThemeOption(index - 1);
            }
            else if (event.key === 'Escape') {
                event.preventDefault();
                closeThemeMenu(true);
            }
            else if (event.key === 'Tab') {
                closeThemeMenu();
            }
        });
    });
    document.addEventListener('click', (event) => {
        if (!themeMenu.contains(event.target))
            closeThemeMenu();
    });
    const syncLanguageMenu = (nextLanguage) => {
        const selectedOption = languageOptions.find((option) => option.dataset.languageValue === nextLanguage) || languageOptions[0];
        const selectedLanguage = selectedOption.dataset.languageValue;
        languageSwitch.dataset.value = selectedLanguage;
        languageValue.textContent = selectedOption.textContent.trim();
        languageOptions.forEach((option) => {
            option.setAttribute('aria-selected', String(option === selectedOption));
        });
    };
    const closeLanguageMenu = (restoreFocus = false) => {
        languageMenu.classList.remove('is-open');
        languageSwitch.setAttribute('aria-expanded', 'false');
        if (restoreFocus)
            languageSwitch.focus();
    };
    const openLanguageMenu = () => {
        languageMenu.classList.add('is-open');
        languageSwitch.setAttribute('aria-expanded', 'true');
    };
    const focusLanguageOption = (index) => {
        languageOptions[(index + languageOptions.length) % languageOptions.length].focus();
    };
    languageSwitch.addEventListener('click', () => {
        if (languageMenu.classList.contains('is-open'))
            closeLanguageMenu();
        else
            openLanguageMenu();
    });
    languageSwitch.addEventListener('keydown', (event) => {
        if (event.key === 'Escape') {
            event.preventDefault();
            closeLanguageMenu(true);
        }
        else if (event.key === 'ArrowDown' || event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            openLanguageMenu();
            focusLanguageOption(0);
        }
        else if (event.key === 'ArrowUp') {
            event.preventDefault();
            openLanguageMenu();
            focusLanguageOption(-1);
        }
    });
    languageOptions.forEach((option, index) => {
        option.addEventListener('click', () => {
            applyLanguage(option.dataset.languageValue);
            closeLanguageMenu(true);
        });
        option.addEventListener('keydown', (event) => {
            if (event.key === 'ArrowDown') {
                event.preventDefault();
                focusLanguageOption(index + 1);
            }
            else if (event.key === 'ArrowUp') {
                event.preventDefault();
                focusLanguageOption(index - 1);
            }
            else if (event.key === 'Escape') {
                event.preventDefault();
                closeLanguageMenu(true);
            }
            else if (event.key === 'Tab') {
                closeLanguageMenu();
            }
        });
    });
    document.addEventListener('click', (event) => {
        if (!languageMenu.contains(event.target))
            closeLanguageMenu();
    });
    const applyLanguage = (nextLanguage) => {
        language = nextLanguage === 'zh' ? 'zh' : 'en';
        const copy = translations[language];
        document.documentElement.lang = language;
        document.title = copy.title;
        document.querySelectorAll('[data-i18n]').forEach((element) => {
            const translated = copy[element.dataset.i18n];
            if (translated)
                element.textContent = translated;
        });
        document.querySelectorAll('[data-i18n-placeholder]').forEach((element) => {
            const translated = copy[element.dataset.i18nPlaceholder];
            if (translated)
                element.placeholder = translated;
        });
        document.querySelectorAll('[data-i18n-aria]').forEach((element) => {
            const translated = copy[element.dataset.i18nAria];
            if (translated)
                element.setAttribute('aria-label', translated);
        });
        syncLanguageMenu(language);
        syncThemeMenu(themeSwitch.dataset.value || 'system');
        resetButtons.forEach((button) => {
            const reference = button.dataset.resetRef;
            button.setAttribute('aria-label', language === 'zh'
                ? `重置 ${reference} 的下载量`
                : `Reset the download count for ${reference}`);
        });
        try {
            localStorage.setItem('marketplace-language', language);
        }
        catch (_) { }
        localizeCardCounts();
        if (activeCard)
            renderPackageModal(activeCard);
        update();
    };
    const update = () => {
        const query = search.value.trim().toLowerCase();
        let visible = 0;
        cards.forEach((card) => {
            const matchesType = selectedType === 'all' || card.dataset.type === selectedType;
            const matchesSource = source.value === 'all' || card.dataset.source === source.value;
            const matchesQuery = !query || card.dataset.search.includes(query);
            const show = matchesType && matchesSource && matchesQuery;
            card.hidden = !show;
            if (show)
                visible += 1;
        });
        count.textContent = language === 'zh'
            ? `显示 ${formatNumber(visible)} 个软件包`
            : `${formatNumber(visible)} ${visible === 1 ? 'package' : 'packages'} shown`;
        empty.classList.toggle('is-visible', visible === 0);
    };
    const hydrateDownloads = async () => {
        try {
            const response = await fetch('https://api.github.com/repos/chogng/extensions/releases?per_page=100', {
                headers: { Accept: 'application/vnd.github+json' }
            });
            if (!response.ok)
                return;
            const releases = await response.json();
            const byTag = new Map(releases.map((release) => [release.tag_name, release]));
            cards.forEach((card) => {
                const release = byTag.get(card.dataset.releaseTag);
                const asset = release?.assets?.find((candidate) => candidate.name === card.dataset.releaseAsset);
                if (!asset)
                    return;
                const downloads = card.querySelector('[data-download-count]');
                downloads.dataset.count = String(asset.download_count);
                downloads.dataset.state = 'ready';
                card.querySelector('[data-download-link]').href = asset.browser_download_url;
            });
            localizeCardCounts();
        }
        catch (_) { }
    };
    filters.forEach((button) => {
        button.addEventListener('click', () => {
            selectedType = button.dataset.filter;
            filters.forEach((candidate) => {
                const active = candidate === button;
                candidate.classList.toggle('is-active', active);
                candidate.setAttribute('aria-pressed', String(active));
            });
            update();
        });
    });
    search.addEventListener('input', update);
    source.addEventListener('change', update);
    const openPackageModal = (target) => {
        const card = target.closest('[data-package]');
        if (!card)
            return;
        activeCard = card;
        lastOpenTarget = target;
        target.setAttribute('aria-expanded', 'true');
        renderPackageModal(card);
        packageModal.showModal();
    };
    cardOpenTargets.forEach((target) => {
        target.addEventListener('click', () => openPackageModal(target));
        target.addEventListener('keydown', (event) => {
            if (event.key === 'Enter' || event.key === ' ') {
                event.preventDefault();
                openPackageModal(target);
            }
        });
    });
    sourceLinks.forEach((link) => {
        link.addEventListener('click', (event) => event.stopPropagation());
        link.addEventListener('keydown', (event) => event.stopPropagation());
    });
    packageModalClose.addEventListener('click', closePackageModal);
    packageModal.addEventListener('click', (event) => {
        if (event.target === packageModal)
            closePackageModal();
    });
    packageModal.addEventListener('close', () => {
        activeCard = null;
        lastOpenTarget?.setAttribute('aria-expanded', 'false');
        lastOpenTarget?.focus();
        lastOpenTarget = null;
    });
    resetButtons.forEach((button) => {
        button.addEventListener('click', () => {
            if (navigator.clipboard?.writeText) {
                navigator.clipboard.writeText(button.dataset.resetRef).catch(() => { });
            }
            window.open(resetWorkflow, '_blank', 'noopener,noreferrer');
        });
    });
    let storedTheme = 'system';
    try {
        storedTheme = localStorage.getItem('marketplace-theme') || 'system';
    }
    catch (_) { }
    setTheme(storedTheme, false);
    applyLanguage(language);
    hydrateDownloads();
};
void bootstrap().catch((error) => {
    console.error('Extensions catalog failed to load', error);
    const empty = document.querySelector('#empty-state');
    if (empty) {
        empty.textContent = 'The Extensions catalog could not be loaded.';
        empty.classList.add('is-visible');
    }
});
