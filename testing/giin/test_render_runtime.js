const fs = require('fs');
const vm = require('vm');

class ElementMock {
    constructor(id = '', tag = 'div') {
        this.id = id;
        this.tag = tag;
        this.children = [];
        this.attributes = {};
        this.value = 'all';
        this._innerHTML = '';
        this._textContent = '';
        this.style = {};
        this.hidden = id === 'member-detail-modal';
        this._classes = new Set();
        this.classList = {
            add: (cls) => this._classes.add(cls),
            remove: (cls) => this._classes.delete(cls),
            contains: (cls) => this._classes.has(cls)
        };
    }

    setAttribute(name, val) {
        this.attributes[name] = val;
        if (name === 'hidden') this.hidden = true;
    }

    removeAttribute(name) {
        delete this.attributes[name];
        if (name === 'hidden') this.hidden = false;
    }

    getAttribute(name) {
        return Object.prototype.hasOwnProperty.call(this.attributes, name) ? this.attributes[name] : null;
    }

    appendChild(child) {
        if (child && child.tag === 'fragment') {
            while (child.children.length > 0) {
                this.children.push(child.children.shift());
            }
            return child;
        }
        this.children.push(child);
        return child;
    }

    get innerHTML() {
        return this._innerHTML;
    }

    set innerHTML(html) {
        this._innerHTML = html;
        this.children = [];
    }

    get textContent() {
        return this._textContent;
    }

    set textContent(text) {
        this._textContent = text;
        this._innerHTML = text;
    }

    addEventListener(event, fn) {}
}

const elements = {};
function getElement(id) {
    if (!elements[id]) {
        elements[id] = new ElementMock(id);
    }
    return elements[id];
}

const domContentLoadedCallbacks = [];

const docElement = new ElementMock('html', 'html');
const tbody = new ElementMock('tbody', 'members-tbody');
const partyTbody = new ElementMock('tbody', 'party-tbody');

let copiedClipboardText = '';
let lastReplacedUrl = '';

const globalMock = {
    document: {
        title: '日本の国会議員 属性データ可視化ダッシュボード',
        documentElement: docElement,
        body: {
            appendChild: () => {},
            removeChild: () => {}
        },
        getElementById: (id) => getElement(id),
        querySelector: (sel) => {
            if (sel === '#members-table tbody') return tbody;
            if (sel === '#party-table tbody') return partyTbody;
            return new ElementMock();
        },
        querySelectorAll: (sel) => [],
        createElement: (tag) => new ElementMock('', tag),
        createDocumentFragment: () => new ElementMock('', 'fragment'),
        addEventListener: (event, fn) => {
            if (event === 'DOMContentLoaded') {
                domContentLoadedCallbacks.push(fn);
            }
        }
    },
    window: {},
    location: {
        protocol: 'https:',
        href: 'https://giin.sibw.dev/',
        pathname: '/',
        search: '',
        hash: ''
    },
    history: {
        replaceState: (_state, _title, url) => {
            lastReplacedUrl = url;
            const qIdx = String(url).indexOf('?');
            globalMock.location.search = qIdx >= 0 ? String(url).slice(qIdx) : '';
            globalMock.location.href = `https://giin.sibw.dev${url}`;
        }
    },
    navigator: {
        clipboard: {
            writeText: (text) => {
                copiedClipboardText = text;
            }
        }
    },
    URLSearchParams: URLSearchParams,
    setTimeout: () => 1,
    clearTimeout: () => {},
    console: console,
    Date: Date,
    Math: Math,
    Number: Number,
    isFinite: isFinite,
    parseInt: parseInt,
    parseFloat: parseFloat,
    String: String,
    Object: Object,
    Array: Array,
    Set: Set,
    RegExp: RegExp,
    Promise: Promise
};
globalMock.window = globalMock;
globalMock.window.addEventListener = () => {};

const context = vm.createContext(globalMock);

const dataJs = fs.readFileSync('data.js', 'utf8');
vm.runInContext(dataJs, context);

const partyColorsJs = fs.readFileSync('party_colors.js', 'utf8');
vm.runInContext(partyColorsJs, context);

const summaryJs = fs.readFileSync('seijishikin_summary.js', 'utf8');
vm.runInContext(summaryJs, context);

const appJs = fs.readFileSync('app.js', 'utf8');
vm.runInContext(appJs, context);

// DOMContentLoaded 発火
domContentLoadedCallbacks.forEach(fn => fn());

console.log('--- Checking Drop 22 Requirements ---');

// 1. Theme
const theme = docElement.getAttribute('data-theme');
console.log('1. Default theme on documentElement:', theme);
if (theme !== 'light') {
    throw new Error(`Expected default theme to be 'light', but got '${theme}'`);
}

// 2. Initial Sort
const curSort = vm.runInContext('currentSort', context);
console.log('2. currentSort state:', curSort);
if (curSort.field !== 'id' || curSort.direction !== 1) {
    throw new Error(`Expected currentSort { field: 'id', direction: 1 }, got: ${JSON.stringify(curSort)}`);
}
console.log('   ID sort header text:', getElement('sort-id').textContent);
if (!getElement('sort-id').textContent.includes('▲')) {
    throw new Error('ID sort header should contain ▲ indicator');
}

// 3. Status Bar Placement & Text
const expectedMemberCount = vm.runInContext('window.DIET_DATA.members.length', context);
if (expectedMemberCount < 700) {
    throw new Error(`Expected >= 700 members in data.js, got ${expectedMemberCount}`);
}
console.log('3. Pagination/Status text:', getElement('pagination-info').textContent);
if (!getElement('pagination-info').textContent.includes(String(expectedMemberCount))) {
    throw new Error(`Status bar should display member count (${expectedMemberCount})`);
}

// 4. BAN-02: 0-count options
console.log('4. Checking filter options (BAN-02):');
['filter-party', 'filter-birthplace', 'filter-school'].forEach(id => {
    const el = getElement(id);
    el.children.forEach(opt => {
        if (opt.textContent && opt.textContent.includes('(0名)')) {
            throw new Error(`Found 0-count option in ${id}: ${opt.textContent}`);
        }
    });
});
console.log('   All filter options have count > 0! (BAN-02 satisfied)');

// 5. Table Rows & escapeHtml (BAN-10)
console.log('5. Members table row count:', tbody.children.length);
if (tbody.children.length !== expectedMemberCount) {
    throw new Error(`Expected ${expectedMemberCount} rows, got ${tbody.children.length}`);
}

// Check first row ID & 13-column layout (Drop 27)
const firstRow = tbody.children[0];
console.log('   First row HTML sample:', firstRow.innerHTML.slice(0, 120));
if (!firstRow.innerHTML.includes('001')) {
    throw new Error('First row should have ID 001 under ascending ID sort');
}
const tdMatches = firstRow.innerHTML.match(/<td(?:\s|>)/g) || [];
if (tdMatches.length !== 13) {
    throw new Error(`Expected 13 columns (with political org, R6 income, and R6 expenditure columns), got ${tdMatches.length}`);
}
if (firstRow.innerHTML.includes('工学部')) {
    throw new Error('Faculty should not appear directly inside the table row');
}
if (!firstRow.innerHTML.includes('class="member-name-btn"') || !firstRow.innerHTML.includes('class="profile-link-icon"')) {
    throw new Error('Name cell must include both member-name-btn and profile-link-icon');
}
const m001Summary = vm.runInContext(
    "window.SEIJISHIKIN_DATA && window.SEIJISHIKIN_DATA.by_member_id && window.SEIJISHIKIN_DATA.by_member_id['001']",
    context
);
if (!m001Summary || !(m001Summary.org_count >= 1) || !(m001Summary.total_income > 0) || !(m001Summary.total_expenditure > 0)) {
    throw new Error('Expected member 001 summary data with org_count >= 1 and positive income/expenditure');
}
const expectedM001Income = `${Number(m001Summary.total_income).toLocaleString('ja-JP')}円`;
const expectedM001Expense = `${Number(m001Summary.total_expenditure).toLocaleString('ja-JP')}円`;
const m001OrgNames = (m001Summary.orgs || []).map(o => o.org_name).filter(Boolean);
if (!firstRow.innerHTML.includes('class="org-name-list"') || !m001OrgNames.some(nm => firstRow.innerHTML.includes(nm))) {
    throw new Error('First row (ID 001) should render org names from SEIJISHIKIN_DATA in org-name-list');
}
if (!firstRow.innerHTML.includes(expectedM001Income) || !firstRow.innerHTML.includes(expectedM001Expense)) {
    throw new Error(`First row (ID 001) should render summed income (${expectedM001Income}) and expenditure (${expectedM001Expense})`);
}

// 6. Member Detail Popup Modal (Drop 25 & Drop 27)
vm.runInContext("openMemberModal('001')", context);
const modalEl = getElement('member-detail-modal');
if (modalEl.hidden !== false || modalEl.getAttribute('hidden') !== null) {
    throw new Error('openMemberModal should open the modal (remove hidden)');
}
const modalName = getElement('modal-member-name').textContent;
const modalFuri = getElement('modal-member-furigana').textContent;
const modalBody = getElement('modal-member-body').innerHTML;
const modalFooter = getElement('modal-member-footer').innerHTML;
if (!modalName.includes('逢沢') || !modalFuri.includes('あいさわ')) {
    throw new Error(`Unexpected modal header: ${modalName} / ${modalFuri}`);
}
if (!modalBody.includes('工学部') || !modalBody.includes('慶應義塾大学')) {
    throw new Error('Modal body must display faculty (工学部) and school');
}
const m001FirstUrl = ((m001Summary.orgs || []).find(o => o.source_url && /^https?:\/\//i.test(o.source_url)) || {}).source_url || '';
if (!modalBody.includes('関係政治団体') || (m001Summary.org_count >= 2 && !modalBody.includes(`合計 (${m001Summary.org_count}団体)`)) || (m001FirstUrl && !modalBody.includes(m001FirstUrl))) {
    throw new Error(`Modal body must display per-org finance table, total row (${m001Summary.org_count}団体), and PDF link (${m001FirstUrl}) for member 001`);
}
if (!modalFooter.includes('001.html') || !modalFooter.includes('🔗')) {
    throw new Error('Modal footer must include external profile link');
}
const noOrgMember = vm.runInContext(
    "window.DIET_DATA.members.find(m => !(window.SEIJISHIKIN_DATA && window.SEIJISHIKIN_DATA.by_member_id && window.SEIJISHIKIN_DATA.by_member_id[m.id] && window.SEIJISHIKIN_DATA.by_member_id[m.id].org_count > 0))",
    context
);
if (!noOrgMember || !noOrgMember.id) {
    throw new Error('Expected at least one member without registered political orgs for modal-finance-empty check');
}
vm.runInContext(`openMemberModal('${noOrgMember.id}')`, context);
const modalBodyNoOrg = getElement('modal-member-body').innerHTML;
if (!modalBodyNoOrg.includes('modal-finance-empty')) {
    throw new Error(`Member without registered political orgs (${noOrgMember.id}) should display modal-finance-empty notice`);
}
vm.runInContext('closeMemberModal()', context);
if (modalEl.hidden !== true || modalEl.getAttribute('hidden') === null) {
    throw new Error('closeMemberModal should hide the modal');
}
console.log('6. Member detail popup modal open/content/close checks passed!');

// 7. R6 Income / Expenditure Sort & Null-Last Placement (Drop 27)
vm.runInContext("handleTableSort('income')", context);
if (!getElement('sort-income').textContent.includes('▼')) {
    throw new Error('Income sort header should default to descending (▼)');
}
const topIncomeRow = tbody.children[0].innerHTML;
const bottomIncomeRowDesc = tbody.children[tbody.children.length - 1].innerHTML;
if (!topIncomeRow.includes('円') || !bottomIncomeRowDesc.includes('>-<')) {
    throw new Error('Descending income sort must put funded members first and missing (-) at bottom');
}
vm.runInContext("handleTableSort('income')", context);
if (!getElement('sort-income').textContent.includes('▲')) {
    throw new Error('Second click on income sort header should toggle to ascending (▲)');
}
const bottomIncomeRowAsc = tbody.children[tbody.children.length - 1].innerHTML;
if (!bottomIncomeRowAsc.includes('>-<')) {
    throw new Error('Ascending income sort must still keep missing (-) at bottom');
}
vm.runInContext("handleTableSort('expenditure')", context);
if (!getElement('sort-expenditure').textContent.includes('▼')) {
    throw new Error('Expenditure sort header should default to descending (▼)');
}
console.log('7. R6 income & expenditure sort checks passed!');

// 8. Multi-Year Switching & Modal Year Tabs (Drop 28 / Drop 77)
const fySelect = getElement('filter-fiscal-year');
if (fySelect.value !== '令和7年') {
    throw new Error(`Expected initial filter-fiscal-year value '令和7年', got '${fySelect.value}'`);
}
if (!getElement('members-source-note').textContent.includes('R7収入額') || !getElement('members-source-note').textContent.includes('都道府県選挙管理委員会')) {
    throw new Error('Source note must mention R7収入額 and 都道府県選挙管理委員会 for 令和7年');
}

vm.runInContext(`
    const mockY6 = {
        fiscal_year: '令和6年',
        short_label: 'R6',
        by_member_id: {
            '001': {
                total_income: 5936824,
                total_expenditure: 3000000,
                org_count: 1,
                orgs: [{
                    org_name: '自由主義研究会',
                    income: 5936824,
                    expenditure: 3000000,
                    verified: 'exact',
                    pdf_filename: '102260_0026.pdf',
                    source_url: 'https://www.soumu.go.jp/102260_0026.pdf'
                }]
            }
        }
    };
    initSeijishikinYears({
        default_year: '令和7年',
        available_years: ['令和7年', '令和6年'],
        years: {
            '令和7年': {
                fiscal_year: '令和7年',
                short_label: 'R7',
                release_id: 'SS20261127',
                by_member_id: {
                    '001': {
                        total_income: 8888000,
                        total_expenditure: 4444000,
                        org_count: 1,
                        orgs: [{
                            org_name: 'テスト令和7政治団体',
                            income: 8888000,
                            expenditure: 4444000,
                            verified: 'exact',
                            pdf_filename: 'mock_r7.pdf',
                            source_url: 'https://www.soumu.go.jp/mock_r7.pdf'
                        }]
                    }
                }
            },
            '令和6年': mockY6
        }
    });
    currentSort = { field: 'id', direction: 1 };
    applyFiscalYearToMembers(currentFiscalYear);
    populateFiscalYearFilter();
    updateFiscalYearUI();
    updateSortHeaders();
    renderMembersList();
`, context);

if (getElement('filter-fiscal-year').value !== '令和7年') {
    throw new Error('Fiscal year selector must default to latest year 令和7年 when 2 years exist');
}
if (!getElement('sort-income').textContent.includes('R7収入額') || !getElement('sort-expenditure').textContent.includes('R7支出額')) {
    throw new Error('Sort headers must dynamically update to R7収入額 / R7支出額');
}
if (!tbody.children[0].innerHTML.includes('8,888,000円') || !tbody.children[0].innerHTML.includes('テスト令和7政治団体')) {
    throw new Error('Table row 001 must render R7 data after switching to 令和7年');
}

vm.runInContext("openMemberModal('001')", context);
const modalBodyY7 = getElement('modal-member-body').innerHTML;
if (!modalBodyY7.includes('modal-finance-year-tabs') || !modalBodyY7.includes('令和7年分') || !modalBodyY7.includes('令和6年分')) {
    throw new Error('Modal must show year switch tabs when >=2 years exist');
}
if (!modalBodyY7.includes('テスト令和7政治団体') || !modalBodyY7.includes('R7収入額')) {
    throw new Error('Modal must default to selected year 令和7年 breakdown');
}
vm.runInContext("openMemberModal('001', '令和6年')", context);
const modalBodyY6Tab = getElement('modal-member-body').innerHTML;
if (!modalBodyY6Tab.includes('自由主義研究会') || !modalBodyY6Tab.includes('5,936,824円')) {
    throw new Error('Modal year tab switch to 令和6年 must display 令和6年 breakdown');
}
vm.runInContext("handleFiscalYearChange('令和6年')", context);
if (!getElement('sort-income').textContent.includes('R6収入額') || !tbody.children[0].innerHTML.includes('5,936,824円')) {
    throw new Error('Switching filter-fiscal-year back to 令和6年 must restore R6 header and values');
}
console.log('8. Multi-year selector, dynamic headers & modal year tab checks passed!');

// 9. Modal Donor Link to Mekuru (/donors?member=...) (migrated from inline tab)
vm.runInContext("openMemberModal('001', '令和6年')", context);
const modalDonorHtml = getElement('modal-member-body').innerHTML;
if (!modalDonorHtml.includes('寄附者内訳') || !modalDonorHtml.includes('https://mekuru.sibw.dev/donors?member=001') || !modalDonorHtml.includes('Mekuru')) {
    throw new Error('Modal must render Mekuru donor analytics link for member 001');
}
console.log('9. Modal Mekuru donor analytics link checks passed!');

// 10. 2-Tab Switching (Summary / Members) + External Donor Analytics Link
const summaryPanel = getElement('summary-tab-panel');
const membersSec = getElement('members-section');
if (summaryPanel.hidden !== false || membersSec.hidden !== true) {
    throw new Error('Default active tab must be summary-tab-panel with members hidden');
}
const indexHtmlContent = fs.readFileSync('index.html', 'utf8');
if (indexHtmlContent.includes('id="tab-link-donor-analytics"') || indexHtmlContent.includes('data-tab-external-link')) {
    throw new Error('External donor analytics link must not be rendered as a tab in #data-tabs-bar');
}
const headerMatch = indexHtmlContent.match(/<header>[\s\S]*?<\/header>/);
if (!headerMatch) {
    throw new Error('index.html must contain <header> block');
}
const headerHtml = headerMatch[0];
if (!headerHtml.includes('id="header-link-fundmesh"') || !headerHtml.includes('https://mekuru.sibw.dev/')) {
    throw new Error('Header must include link to Mekuru (https://mekuru.sibw.dev/)');
}
if (!headerHtml.includes('id="header-link-donor-analytics"') || !headerHtml.includes('https://mekuru.sibw.dev/donors')) {
    throw new Error('Header must include link to Mekuru /donors');
}
if (headerHtml.includes('id="last-updated-text"')) {
    throw new Error('last-updated-text must be moved out of <header>');
}
const summarySectionMatch = indexHtmlContent.match(/<section id="summary-section"[\s\S]*?<\/section>/);
if (!summarySectionMatch || !summarySectionMatch[0].includes('id="last-updated-text"')) {
    throw new Error('last-updated-text must be placed inside #summary-section');
}
if (indexHtmlContent.includes('id="tab-btn-donor-analytics"') || indexHtmlContent.includes('id="donor-analytics-section"') || indexHtmlContent.includes('seijishikin_donors.js')) {
    throw new Error('Retired donor-analytics tab and seijishikin_donors.js script must be removed from index.html');
}
vm.runInContext("switchDataTab('members-section')", context);
if (summaryPanel.hidden !== true || membersSec.hidden !== false || getElement('tab-btn-members').getAttribute('aria-selected') !== 'true') {
    throw new Error('switchDataTab(members-section) failed to activate members tab');
}
vm.runInContext("switchDataTab('summary-tab-panel')", context);
if (summaryPanel.hidden !== false || getElement('tab-btn-summary').getAttribute('aria-selected') !== 'true') {
    throw new Error('switchDataTab(summary-tab-panel) failed to restore summary tab');
}
console.log('10. 2-tab switching & external donor analytics link checks passed!');

// 11. Party color palette checks (SSoT party_colors.js)
const colorChecks = [
    ['自民', '#D32F2F'], ['維新', '#6FBA2C'], ['国民', '#FBC02D'],
    ['公明', '#F48FB1'], ['立憲', '#1565C0'], ['参政', '#EF6C00'],
    ['民主改革の会', '#5C6BC0'], ['みらい', '#00BFA5'], ['共産', '#8E24AA'],
    ['いのち', '#D81B60'], ['社民', '#29B6F6'], ['保守', '#1A237E'],
    ['中道', '#607D8B'], ['自由', '#2E7D32'], ['志士', '#795548']
];
colorChecks.forEach(([p, hex]) => {
    const got = vm.runInContext(`getPartyColor('${p}')`, context);
    if (got !== hex) {
        throw new Error(`Expected getPartyColor('${p}') === '${hex}', got '${got}'`);
    }
});
console.log('11. Party color palette checks passed!');

// 11.5 Party table 7-column Shugiin/Sangiin counts & modal caucus change history checks
const partyHeaderRow = indexHtmlContent.match(/<table id="party-table"[\s\S]*?<thead>([\s\S]*?)<\/thead>/);
if (!partyHeaderRow || !partyHeaderRow[1].includes('衆議院') || !partyHeaderRow[1].includes('参議院')) {
    throw new Error('#party-table thead must include 衆議院 and 参議院 columns');
}
if (partyTbody.children.length === 0) {
    throw new Error('#party-table tbody should render party rows');
}
let sumTotal = 0;
let sumShu = 0;
let sumSan = 0;
let sawZeroHouseCell = false;
partyTbody.children.forEach(tr => {
    const cells = tr.innerHTML.match(/<td[^>]*>([\s\S]*?)<\/td>/g) || [];
    if (cells.length !== 7) {
        throw new Error(`Expected 7 columns in #party-table row, got ${cells.length}: ${tr.innerHTML}`);
    }
    const numOf = (html) => {
        const m = String(html).match(/>(\d+)名</);
        return m ? parseInt(m[1], 10) : NaN;
    };
    const tot = numOf(cells[1]);
    const shu = numOf(cells[2]);
    const san = numOf(cells[3]);
    if (Number.isNaN(tot) || Number.isNaN(shu) || Number.isNaN(san) || tot !== shu + san) {
        throw new Error(`Invalid house breakdown in #party-table row: ${tr.innerHTML}`);
    }
    if (shu === 0 || san === 0) sawZeroHouseCell = true;
    sumTotal += tot;
    sumShu += shu;
    sumSan += san;
});
const expectedShuCount = vm.runInContext("window.DIET_DATA.members.filter(m => m.house === '衆議院').length", context);
const expectedSanCount = vm.runInContext("window.DIET_DATA.members.filter(m => m.house === '参議院').length", context);
if (sumTotal !== expectedMemberCount || sumShu !== expectedShuCount || sumSan !== expectedSanCount) {
    throw new Error(`#party-table sums mismatch: got total=${sumTotal}/shu=${sumShu}/san=${sumSan}, expected ${expectedMemberCount}/${expectedShuCount}/${expectedSanCount}`);
}
if (!sawZeroHouseCell) {
    throw new Error('Expected at least one single-house caucus row displaying 0名');
}
vm.runInContext("openMemberModal('001')", context);
if (getElement('modal-member-body').innerHTML.includes('modal-history-section')) {
    throw new Error('Member without party_history changes (001) must NOT display modal-history-section');
}
const changedMemberId = vm.runInContext(
    "(window.DIET_DATA.members.find(m => Array.isArray(m.party_history) && m.party_history.some(e => e.type === 'change')) || {}).id || ''",
    context
);
if (changedMemberId) {
    vm.runInContext(`openMemberModal('${changedMemberId}')`, context);
    const histBody = getElement('modal-member-body').innerHTML;
    if (!histBody.includes('modal-history-section') || !histBody.includes('会派の所属変更履歴') || !histBody.includes('→')) {
        throw new Error(`Changed member (${changedMemberId}) must display modal-history-section with transition arrow`);
    }
}
vm.runInContext("closeMemberModal()", context);
console.log(`11.5 Party table 7-col breakdown (${sumShu}+${sumSan}=${sumTotal}) & modal caucus history checks passed! (changedMember=${changedMemberId || 'none'})`);

// 12. URL parameter restore, real-time URL sync, share copy & toast checks (Drop 52)
vm.runInContext("restoreStateFromUrl('?member=001');", context);
if (getElement('member-detail-modal').hidden !== false) {
    throw new Error('Expected member-detail-modal to open when ?member=001 is restored');
}
if (!globalMock.document.title.includes('逢沢')) {
    throw new Error(`Expected document.title to include member name, got '${globalMock.document.title}'`);
}
const memberShareUrl = vm.runInContext("buildShareUrl();", context);
if (!memberShareUrl.includes('member=001')) {
    throw new Error(`Expected buildShareUrl() to include member=001, got '${memberShareUrl}'`);
}
if (!getElement('modal-member-footer').innerHTML.includes('modal-share-btn')) {
    throw new Error('Expected modal-member-footer to include .modal-share-btn');
}
vm.runInContext("closeMemberModal();", context);
const afterCloseUrl = vm.runInContext("buildShareUrl();", context);
if (afterCloseUrl.includes('member=001')) {
    throw new Error(`Expected member=001 to be removed after closeMemberModal(), got '${afterCloseUrl}'`);
}

vm.runInContext("restoreStateFromUrl('?tab=members&house=衆議院&party=自民&sort=age&dir=desc');", context);
if (getElement('members-section').hidden !== false || getElement('summary-tab-panel').hidden !== true) {
    throw new Error('Expected members tab to be active after ?tab=members restore');
}
if (getElement('filter-house').value !== '衆議院' || getElement('filter-party').value !== '自民') {
    throw new Error('Expected house=衆議院 & party=自民 filters to be restored');
}
const sortAfterRestore = vm.runInContext('currentSort', context);
if (sortAfterRestore.field !== 'age' || sortAfterRestore.direction !== -1) {
    throw new Error(`Expected sort age desc (-1), got ${JSON.stringify(sortAfterRestore)}`);
}

vm.runInContext("copyShareUrl();", context);
if (!copiedClipboardText.includes('tab=members') || !copiedClipboardText.includes('house=') || !copiedClipboardText.includes('sort=age')) {
    throw new Error(`Expected clipboard URL to preserve state params, got '${copiedClipboardText}'`);
}
const toastEl = getElement('share-toast');
if (toastEl.hidden !== false || !toastEl.textContent.includes('コピー')) {
    throw new Error('Expected share-toast to become visible with copy confirmation text');
}

// Legacy ?tab=donor-analytics bookmark falls back cleanly to summary tab
vm.runInContext("restoreStateFromUrl('?tab=donor-analytics');", context);
if (getElement('summary-tab-panel').hidden !== false || getElement('members-section').hidden !== true) {
    throw new Error('Expected legacy ?tab=donor-analytics to fall back to summary-tab-panel');
}

// Initial boot guard check: location.search must not be stripped by setupDataTabs() before fetchData() restores it
globalMock.location.search = '?member=001';
globalMock.location.href = 'https://giin.sibw.dev/?member=001';
vm.runInContext("hasInitializedUrlSync = false; setupDataTabs(); fetchData();", context);
if (getElement('member-detail-modal').hidden !== false || !globalMock.location.search.includes('member=001')) {
    throw new Error(`Expected initial load to preserve and restore ?member=001, got search='${globalMock.location.search}'`);
}
console.log('12. URL parameter restore, real-time URL sync, share copy & toast checks passed!');

console.log('\nALL DROP 22, DROP 25, DROP 27, DROP 28, DROP 30, DROP 32, DROP 37, DROP 38, DROP 39, DROP 52 & TAB UNIT CHECKS PASSED SUCCESSFULLY!');
