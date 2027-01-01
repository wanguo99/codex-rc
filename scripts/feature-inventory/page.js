'use strict'
// Static, local report. Repository strings must enter the DOM via escape() or textContent.
;(() => {
  const $ = (id) => document.getElementById(id)
  const d = JSON.parse($('inventory').textContent)
  const stats = d.stats
  const review = d.comparison
  const choices = Object.keys(review.actions)
  const projects = Object.keys(review.projects)
  const focusOptions = review.focus.map((item, i) => [String(i + 1), `${i + 1} · ${item.title}`])
  const reviewProjects = (item) => [...new Set(item.refs.map((ref) => review.sources[ref].project))]
  const actionClass = (name) => 's' + [0, 1, 3, 4, 5][choices.indexOf(name)]
  const esc = (text) =>
    String(text ?? '').replace(
      /[&<>"']/g,
      (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
    )
  const fmt = (n) => new Intl.NumberFormat('en-US').format(n)
  const el = (tag, cls, body) => `<${tag} class="${cls}">${body}</${tag}>`
  const idEl = (txt) => el('span', 'id', esc(txt))
  const code = (txt) => el('code', '', esc(txt))
  const quiet = (txt) => el('span', 'quiet', esc(txt))
  const optButton = (label, key, value, active = false, cls = '') =>
    `<button type="button" data-key="${key}" data-val="${esc(value)}" class="${cls} ${active ? 'active' : ''}" aria-pressed="${active}">${label}</button>`
  const pages = {
    features: ['功能清单', '主线功能清单'],
    review: ['方案对照', '逐项方案对照'],
    api: ['接口协议', '接口与协议'],
    files: ['代码核销', '文件与代码核销'],
    gaps: ['迁移差距', 'Rust 迁移差距'],
    evidence: ['验证记录', '验证与复查'],
  }
  const parts = {
    api: ['http', 'ws', 'native', 'public', 'db'],
    files: ['files', 'commits', 'changes', 'delta', 'support'],
    evidence: ['runs', 'checks', 'pending', 'tests'],
  }
  const statuses = Object.keys(d.status)
  const domains = Object.keys(stats.domain)
  const gradeOptions = Object.keys(d.grade)
  const limit = 32
  const byId = new Map(d.rows.map((row, i) => [row[0], i]))
  const upgrades = new Map(d.tables.delta.rows.map((row) => [row[0], row]))
  const deltaOptions = Object.entries(stats.upgrade.categories)
    .filter(([, count]) => count)
    .map(([label, count]) => [label, label + ' · ' + fmt(count)])
  deltaOptions.push(['未变', '条目未变 · ' + fmt(stats.upgrade.unchanged)])
  const statusBadge = (status) =>
    `<span class="badge s${statuses.indexOf(status)}" title="${esc(d.status[status])}"><i class="dot"></i>${esc(status)}</span>`
  const tokens = (text) =>
    el(
      'div',
      'tokens',
      text
        .split(';')
        .map((s) => code(s.trim()))
        .join(''),
    )
  const refs = (text) =>
    el(
      'div',
      'linkset',
      text
        .split(',')
        .filter((v) => byId.has(v))
        .map(
          (v) =>
            `<button type="button" class="ref" title="${esc(d.rows[byId.get(v)][1])}" data-id="${esc(v)}">${esc(v)}</button>`,
        )
        .join(''),
    )
  const locs = (text, index = 12) =>
    text === '-' || !text
      ? ''
      : text.split(';').map((txt) => {
          const ref = txt.startsWith('^') ? txt.slice(1) : d.prefix[index] + txt
          return ref
        })
  const pin = (key, note = '') =>
    el(
      'div',
      'pin',
      esc(key) +
        (d.names[key] ? ' ' + el('span', '', esc(d.names[key])) : '') +
        (note ? `<small>${esc(note)}</small>` : ''),
    )
  const pins = (text, index = 12) => {
    const items = locs(text, index)
    return items ? items.map((key) => pin(key)).join('') : quiet('无对应位置')
  }
  const box = (label, html, wide = false) =>
    el('div', 'cell' + (wide ? ' double' : ''), el('h3', '', esc(label)) + html)
  const paragraph = (s) => el('p', '', esc(s))
  const field = (label, html, wide = false) =>
    el('dl', 'field' + (wide ? ' wide' : ''), el('dt', '', esc(label)) + el('dd', '', html))
  const goId = (id, txt = '查看单项') => `<a href="#${esc(id)}">${esc(txt)}</a>`
  function proofBadge(id) {
    const grade = getGrade(id)
    const [, a, b] = d.meta[id]
    const side =
      state.source === 'rust'
        ? 'Rust'
        : state.source === 'main'
          ? '主线'
          : a === b
            ? '两侧'
            : b === grade
              ? 'Rust'
              : '主线'
    const text = grade === '无直接测试' && !state.source ? grade : side + ' ' + grade
    return el('span', 'grade', esc(text))
  }
  const listSearch = new Map()
  const runNotes = new Map(d.tables.runs.rows.map((row) => [row[0], row[5]]))
  const norm = (s) => s.normalize('NFKC').toLowerCase().replace(/\s+/gu, ' ')
  const searchIndex = d.rows.map((row) => {
    const id = row[0]
    const pointers = [4, 5, 10, 12].flatMap((n) => locs(row[n], n) || [])
    for (const [p, i] of d.cases[id]) pointers.push(p + ':' + i)
    return norm(
      [
        ...row,
        stats.domain[id.slice(0, 3)].name,
        ...d.meta[id],
        ...pointers.map((k) => k + ' ' + (d.names[k] || '')),
        ...d.cases[id].map((ref) => ref[5]),
        ...(d.mainChecks[id] || []).map((name) => name + ' ' + runNotes.get(name)),
        d.observations[id] || '',
        d.orderObservations[id] || '',
        ...(d.special[id] || []),
      ].join(' '),
    )
  })
  let state
  let matches = []
  let topic = ''
  let timer
  function fromHash() {
    const [screen, params = ''] = location.hash.slice(1).split(/\?(.*)/s)
    const parsed = Object.fromEntries(new URLSearchParams(params))
    const page = Object.hasOwn(pages, screen) ? screen : 'features'
    const tab = parts[page]?.includes(parsed.tab) ? parsed.tab : (parts[page]?.[0] ?? page)
    return {
      page,
      tab,
      id: byId.has(screen) ? screen : '',
      q: (parsed.q || '').slice(0, 400),
      domain: domains.includes(parsed.domain) ? parsed.domain : '',
      status: statuses.includes(parsed.status) ? parsed.status : '',
      delta:
        ['features', 'gaps', 'review'].includes(page) && deltaOptions.some(([k]) => k === parsed.delta)
          ? parsed.delta
          : '',
      grade: page !== 'review' && gradeOptions.includes(parsed.grade) ? parsed.grade : '',
      source: page !== 'review' && ['main', 'rust'].includes(parsed.source) ? parsed.source : '',
      priority: page === 'gaps' && d.plan.some((x) => x[0] === parsed.priority) ? parsed.priority : '',
      action: page === 'review' && choices.includes(parsed.action) ? parsed.action : '',
      project: page === 'review' && projects.includes(parsed.project) ? parsed.project : '',
      relation: page === 'review' && Object.hasOwn(review.relations, parsed.relation) ? parsed.relation : '',
      focus: page === 'review' && focusOptions.some(([id]) => id === parsed.focus) ? parsed.focus : '',
      kind: parsed.kind || '',
      sub: parsed.sub || '',
      n: Math.max(1, parseInt(parsed.n, 10) || 1),
    }
  }
  function persist() {
    const args = new URLSearchParams()
    for (const key of [
      'tab',
      'q',
      'domain',
      'status',
      'delta',
      'grade',
      'source',
      'priority',
      'action',
      'project',
      'relation',
      'focus',
      'kind',
      'sub',
      'n',
    ]) {
      if (
        !state[key] ||
        (key === 'n' && state[key] === 1) ||
        (key === 'tab' && (!parts[state.page] || state.tab === parts[state.page][0]))
      )
        continue
      args.set(key, state[key])
    }
    const target = state.id || state.page + (args.size ? '?' + args : '')
    try {
      history.replaceState(null, '', '#' + target)
    } catch {
      /* Some file viewers disable history. Filtering still works. */
    }
  }
  function featurePage() {
    return state.page === 'features' || state.page === 'gaps' || state.page === 'review'
  }
  function searchPool() {
    if (state.page === 'review') {
      if (!listSearch.has(topic))
        listSearch.set(
          topic,
          d.rows.map(([id], i) => {
            const item = review.reviews[id]
            const linked = item.refs.flatMap((ref) => {
              const { project, title, fact, scope, spans } = review.sources[ref]
              const p = review.projects[project]
              return [ref, project, p.name, p.repo, p.sha, title, fact, scope, ...spans]
            })
            return (
              searchIndex[i] +
              ' ' +
              norm(
                [item.action, item.relation, item.assessment, item.proposal, item.test, ...linked].join(' '),
              )
            )
          }),
        )
      return listSearch.get(topic)
    }
    if (featurePage()) return searchIndex
    if (!listSearch.has(topic))
      listSearch.set(
        topic,
        d.tables[topic].rows.map((row) => norm(row.join(' '))),
      )
    return listSearch.get(topic)
  }
  function select(key, label, options, extra = '') {
    return `<select id="select-${key}" aria-label="${esc(label)}" class="${extra} ${state[key] ? 'applied' : ''}" data-filter="${key}"><option value="">${esc(label)}</option>${options
      .map((item) => {
        const [value, text] = Array.isArray(item) ? item : [item, item]
        return `<option value="${esc(value)}" ${state[key] === value ? 'selected' : ''}>${esc(text)}</option>`
      })
      .join('')}</select>`
  }
  function reviewHeader(buckets) {
    const labels = ['', ...choices]
    const totals = labels.map((key) => buckets[key])
    const blocks = labels
      .map((key, i) => {
        const label =
          el('span', 'label', (key ? '<i class="dot"></i>' : '') + esc(key || '全部建议')) +
          el('strong', 'stat', fmt(totals[i]))
        return optButton(
          label,
          'action',
          key,
          state.action === key,
          'bucket ' + (key ? actionClass(key) : ''),
        )
      })
      .join('')
    const stripe = choices
      .map((choice, i) => `<span style="flex:${totals[i + 1]}" class="${actionClass(choice)}"></span>`)
      .join('')
    const intro = el(
      'div',
      'breakdown',
      el('div', 'buckets decisions', blocks) + el('div', 'segments', stripe),
    )
    const project = review.projects[state.project]
    const sample = review.examples[state.project]
    const focus = review.focus[Number(state.focus) - 1]
    const notes = [
      review.actions[state.action],
      review.relations[state.relation],
      project ? project.name + ' · ' + project.sha.slice(0, 8) + '　' + project.scope : '',
    ].filter(Boolean)
    const guidance = notes.length
      ? notes.join('　')
      : '建议与 Rust 状态分开判断。按项目查看参考做法，或从重点问题筛选相关功能。'
    return (
      intro +
      el('div', 'review-hint', esc(guidance)) +
      (sample && !focus && !state.q && !state.domain && !state.action && !state.status && !state.relation
        ? el(
            'div',
            'slab example',
            el('strong', '', esc(project.name + ' · 借鉴案例')) +
              paragraph(sample.idea) +
              el('p', '', el('strong', '', '用于 RC　') + esc(sample.fit)) +
              goId(sample.id, '查看 ' + sample.id + ' 的实现与源码'),
          )
        : '') +
      (focus
        ? el(
            'div',
            'slab topic',
            el('strong', '', esc(focus.stage + ' · ' + focus.title)) +
              paragraph(focus.why) +
              el('p', '', el('strong', '', '建议　') + esc(focus.how)) +
              el('p', '', el('strong', '', '验证　') + esc(focus.test)) +
              refs(focus.ids.join(',')),
          )
        : '')
    )
  }
  function updateHeader() {
    const [, title] = pages[state.page]
    document.title = title + ' · Codex RC'
    $('title').textContent = title
    $('nav').innerHTML = Object.entries(pages)
      .map(
        ([key, [name]]) =>
          `<button type="button" data-page="${key}" ${key === state.page ? 'aria-current="page"' : ''}>${esc(name)}</button>`,
      )
      .join('')
    $('day').textContent = d.day
    const total = fmt(stats.features)
    const intros = {
      features: `${total} 项行为 · ${domains.length} 个功能域`,
      review: `${total} 项评审 · ${projects.length} 个项目 · ${Object.keys(review.sources).length} 条证据`,
      gaps: `${fmt(stats.gaps)} 项需补齐或核实 · 按依赖顺序分组`,
      api: `${stats.httpPaths} 条路径 · ${d.tables.http.rows.length} 个 HTTP 操作 · 2 条 WebSocket 通道`,
      files: `主线 ${stats.files.main} 个文件 · Rust 新增 ${stats.files.rust} 个文件 · ${fmt(stats.totalUnits)} 个单元`,
      evidence: `${fmt(stats.kinds.test)} 个测试注册位置 · ${stats.findings} 条交叉核查记录 · ${stats.open} 组待核实场景`,
    }
    const revision = el(
      'span',
      'revision',
      '主线 ' + code(stats.main.slice(0, 8)) + '　Rust ' + code(stats.rust.slice(0, 8)),
    )
    $('lede').innerHTML =
      intros[state.page] +
      revision +
      (state.page === 'features'
        ? `<a class="topics-link" href="#features?delta=新增">新增 ${fmt(stats.upgrade.categories['新增'])} 项</a><a class="topics-link" href="#files?tab=commits">${stats.upgrade.commits} 次主线提交</a><a class="topics-link" href="#review">逐项方案对照</a><a class="topics-link" href="#evidence?tab=pending">${stats.open} 组待核实场景</a>`
        : '')
    $('footnote').textContent = '静态核销说明代码归属。用例结果、套件结果和实机验证分别记录。'
    $('q').value = state.q
    $('q').placeholder = featurePage() ? '搜索功能、接口、文件、函数或编号' : '搜索当前表格中的任意字段'
    if (state.page === 'review') $('q').placeholder = '搜索建议、项目、源码或编号'
    $('workspace').classList.toggle('wide', !featurePage())
    let highlights = ''
    if (state.page === 'features') {
      const blocks = ['', ...statuses]
        .map((status, i) => {
          const count = status ? stats.status[status] : stats.features
          const label =
            el('span', 'label', (status ? '<i class="dot"></i>' : '') + esc(status || '全部功能')) +
            el('strong', 'stat', fmt(count))
          return optButton(
            label,
            'status',
            status,
            state.status === status,
            'bucket ' + (status ? 's' + (i - 1) : ''),
          )
        })
        .join('')
      const stripe = statuses
        .map((s, i) => (stats.status[s] ? `<span style="flex:${stats.status[s]}" class="s${i}"></span>` : ''))
        .join('')
      highlights = el('div', 'breakdown', el('div', 'buckets', blocks) + el('div', 'segments', stripe))
    } else if (state.page === 'gaps') {
      const stage = d.plan.find((x) => x[0] === state.priority)
      const parts = d.plan.map(([key, name, domain]) => {
        const num = domain.split(',').reduce((n, id) => n + stats.domain[id].gaps, 0)
        return optButton(esc(key + ' ' + name + ' · ' + num), 'priority', key, state.priority === key)
      })
      highlights = el(
        'div',
        'switch',
        optButton('全部阶段', 'priority', '', !state.priority) + parts.join(''),
      )
      highlights += stage
        ? el(
            'div',
            'slab',
            el(
              'strong',
              '',
              esc(stage[0] + ' ' + stage[1] + '　' + (stage[3] === '-' ? '起始阶段' : '依赖 ' + stage[3])),
            ) +
              paragraph(stage[4]) +
              paragraph('验收时，' + stage[5]),
          )
        : el(
            'div',
            'slab',
            paragraph(
              '按主线对齐的建议顺序。只列部分实现、占位、未实现和待核实项。阶段切换可查看前置条件及验收要求。',
            ),
          )
    } else if (parts[state.page]) {
      highlights = el(
        'div',
        'switch',
        parts[state.page]
          .map((key) => {
            const t = d.tables[key]
            return optButton(esc(t.title + ' · ' + fmt(t.rows.length)), 'tab', key, state.tab === key)
          })
          .join(''),
      )
      highlights += el('div', 'slab', paragraph(d.tables[topic].note))
    }
    // Review needs the result set including the query. Its header is built in filtered().
    if (state.page !== 'review') $('highlights').innerHTML = highlights
    if (featurePage()) {
      const range = state.page === 'gaps' ? d.gaps : statuses
      $('options').innerHTML =
        select(
          'domain',
          '全部功能域',
          domains.map((k) => [k, k + ' ' + stats.domain[k].name]),
          'mobile-domain',
        ) +
        select('status', '全部实现状态', range) +
        select('delta', '主线变化', deltaOptions) +
        (state.page === 'review'
          ? select(
              'project',
              '全部参考项目',
              projects.map((p) => [p, review.projects[p].name]),
            ) +
            select('relation', '全部对照关系', Object.keys(review.relations)) +
            select('focus', `按重点问题筛选（${focusOptions.length}）`, focusOptions)
          : select('source', '综合测试', [
              ['main', '主线与共享前端'],
              ['rust', 'Rust 专项'],
            ]) + select('grade', '全部测试结果', gradeOptions))
    } else {
      const table = d.tables[topic]
      $('options').innerHTML = table.filters
        .map(([i, title], k) => {
          const values = [...new Set(table.rows.map((row) => row[i]).filter(Boolean))]
          return select(k ? 'sub' : 'kind', title, values)
        })
        .join('')
    }
  }
  function getGrade(id) {
    return d.meta[id][state.source === 'rust' ? 2 : state.source === 'main' ? 1 : 0]
  }
  function filtered() {
    const query = norm(state.q.trim())
    const words = query.split(' ').filter(Boolean)
    const exact = query.replace(/^#/, '').toUpperCase()
    const singleId = featurePage() && byId.has(exact)
    const index = searchPool()
    const feature = featurePage()
    const rows = feature ? d.rows : d.tables[topic].rows
    const counts = Object.fromEntries(domains.map((k) => [k, 0]))
    const buckets = Object.fromEntries(['', ...choices].map((k) => [k, 0]))
    matches = []
    rows.forEach((r, i) => {
      if (singleId ? r[0] !== exact : !words.every((w) => index[i].includes(w))) return
      if (feature) {
        const id = r[0],
          domain = id.slice(0, 3)
        if (state.id && id !== state.id) return
        if (state.page === 'gaps' && !d.gaps.includes(r[9])) return
        if (state.priority && stats.domain[domain].priority !== state.priority) return
        if (state.status && r[9] !== state.status) return
        if (state.delta && (upgrades.get(id)?.[1] ?? '未变') !== state.delta) return
        if (state.grade && getGrade(id) !== state.grade) return
        if (state.page === 'review') {
          const item = review.reviews[id]
          if (state.relation && item.relation !== state.relation) return
          if (state.project && !reviewProjects(item).includes(state.project)) return
          if (state.focus && !review.focus[Number(state.focus) - 1].ids.includes(id)) return
          if (!state.domain || domain === state.domain) {
            buckets['']++
            buckets[item.action]++
          }
          if (state.action && item.action !== state.action) return
        }
        counts[domain]++
        if (state.domain && domain !== state.domain) return
      } else if (
        d.tables[topic].filters.some(([col], k) => {
          const v = k ? state.sub : state.kind
          return v && r[col] !== v
        })
      )
        return
      matches.push(i)
    })
    if (state.page === 'review') $('highlights').innerHTML = reviewHeader(buckets)
    if (state.page === 'gaps')
      matches.sort((a, b) => d.meta[d.rows[a][0]][3].localeCompare(d.meta[d.rows[b][0]][3]) || a - b)
    if (feature) {
      const scroll = $('domains').scrollTop
      $('domains').innerHTML =
        '<h2>功能域</h2>' +
        ['', ...domains]
          .map((k) => {
            const count = k ? counts[k] : Object.values(counts).reduce((n, x) => n + x, 0)
            const name = k ? el('span', 'code', k) + esc(stats.domain[k].name) : '全部功能域'
            return optButton(name + el('span', 'num', fmt(count)), 'domain', k, state.domain === k)
          })
          .join('')
      $('domains').scrollTop = scroll
    } else $('domains').innerHTML = ''
    $('export').disabled = !matches.length
    $('summary').innerHTML =
      (state.id ? '已定位 ' + esc(state.id) + ' · ' : '') +
      '共 <b>' +
      fmt(matches.length) +
      '</b> 项' +
      (state.domain ? '　' + esc(stats.domain[state.domain].name) : '')
    $('context').textContent =
      state.page === 'review'
        ? '静态评审 · 展开看取舍与源码'
        : feature
          ? (state.source === 'rust'
              ? 'Rust 专项'
              : state.source === 'main'
                ? '主线及共享前端'
                : '综合测试') + ' · 展开查看依据'
          : '展开查看完整记录'
  }

  function entry(i) {
    if (featurePage()) {
      const row = d.rows[i]
      const [id, title, description] = row
      if (state.page === 'review') {
        const item = review.reviews[id]
        const names = reviewProjects(item)
          .map((key) => review.projects[key].name)
          .join(' / ')
        const subtitle = el(
          'div',
          'peer-caption',
          esc(names ? item.relation + '对照 · ' + names : '独立判断 · 本项目约束'),
        )
        return [
          idEl(id) + el('b', '', esc(title)),
          item.proposal,
          actionBadge(item.action) + statusBadge(row[9]),
          subtitle,
        ]
      }
      const lead = state.page === 'gaps' ? row[11] : description
      return [idEl(id) + '<b>' + esc(title) + '</b>', lead, statusBadge(row[9]) + proofBadge(id)]
    }
    const r = d.tables[topic].rows[i]
    const title = (s, sub = '') => idEl(sub) + '<b>' + esc(s) + '</b>'
    const tag = (txt) => el('span', 'badge', esc(txt))
    switch (topic) {
      case 'http':
      case 'public':
        return [
          el('span', 'method', esc(r[1])) + code(r[2]),
          r[9] ? '差异　' + r[9] : [r[4], r[5]].filter(Boolean).join('  ') || r[0],
          tag(r[6]),
        ]
      case 'ws':
        return [title(r[3], r[0]), r[5], tag(r[2])]
      case 'native':
        return [code(r[0]), r[3], tag(r[1])]
      case 'db':
        return [title(r[1], 'v' + r[0]), r[3], tag(r[5] ? '历史保留' : '结构变更')]
      case 'files':
        return [code(r[1]), r[4], tag(r[0] + ' · ' + r[2]) + quiet(fmt(r[5]) + ' 单元')]
      case 'commits':
        return [title(r[2], r[0]), r[3], tag(r[1])]
      case 'changes':
        return [code(r[0]), r[4], tag(r[1]) + quiet(r[2])]
      case 'delta':
        return [title(r[2], r[0]), r[1] === 'Rust 判定变化' ? r[10] : r[7], tag(r[1]) + statusBadge(r[4])]
      case 'support':
        return [code(r[0]), r[2], tag(r[1])]
      case 'tests':
        return [title(r[3], r[1]), r[2], tag(r[6])]
      case 'runs':
        return [title(r[2], r[0]), r[5], tag(r[1]) + tag(r[3])]
      case 'checks':
        return [title(r[2]), r[4], tag(r[0])]
      case 'pending':
        return [title(r[1]), r[3], tag(r[0])]
      default:
        throw new Error('Unknown table')
    }
  }
  function sourceLinks(ref) {
    const source = review.sources[ref]
    const p = review.projects[source.project]
    return source.spans.map((label) => {
      const [path, range] = label.split(':')
      const [first, last] = range.split('-')
      const url = `https://github.com/${p.repo}/blob/${p.sha}/${encodeURI(path)}#L${first}-L${last}`
      return [label, url]
    })
  }
  function actionBadge(name) {
    return `<span class="badge ${actionClass(name)}" title="${esc(review.actions[name])}">${esc(name)}</span>`
  }
  function comparisonDetails(id) {
    const item = review.reviews[id]
    const blocks = item.refs
      .map((ref) => {
        const src = review.sources[ref]
        const p = review.projects[src.project]
        const links = sourceLinks(ref)
          .map(
            ([label, url]) =>
              `<a class="peer-source" href="${esc(url)}" rel="noopener noreferrer" referrerpolicy="no-referrer" target="_blank">${esc(label)} <span aria-hidden="true">↗</span></a>`,
          )
          .join('')
        return el(
          'div',
          'peer-fact',
          el(
            'div',
            'peer-cite',
            idEl(ref) +
              el('strong', '', esc(p.name)) +
              code(p.sha.slice(0, 8)) +
              `<a href="#review?project=${esc(src.project)}">查看该项目</a>`,
          ) +
            el('h4', '', esc(src.title)) +
            paragraph(src.fact) +
            el('p', 'limit', el('strong', '', '适用边界　') + esc(src.scope)) +
            el('div', 'source-list', links),
        )
      })
      .join('')
    return (
      el('h3', '', '方案对照' + actionBadge(item.action) + el('span', 'badge', esc(item.relation))) +
      el(
        'div',
        'comparison cell',
        el('p', 'hint', esc(review.actions[item.action] + ' ' + review.relations[item.relation])) +
          el(
            'div',
            'assessment',
            field('现有取舍', esc(item.assessment)) +
              field('推荐方案', esc(item.proposal)) +
              field('建议验证', esc(item.test)),
          ) +
          (blocks ? paragraph('以下是固定版本的静态证据。点击文件名会在新页面打开 GitHub。') + blocks : ''),
      )
    )
  }
  function featureDetails(row) {
    const id = row[0]
    const [aggregate, main, rust, priority] = d.meta[id]
    const suite = d.cases[id]
    const reviewed = d.special[id] || []
    const context = el(
      'div',
      'meta',
      esc(id.slice(0, 3) + ' ' + stats.domain[id.slice(0, 3)].name) +
        el('span', 'badge', d.gaps.includes(row[9]) ? '迁移建议 ' + priority : '领域分组 ' + priority),
    )
    const details = [
      box('触发与实际流程', paragraph(row[2])),
      box('使用条件', paragraph(row[3])),
      box('接口与协议', tokens(row[6]), true),
      box('前端实现', pins(row[4], 4)),
      box('Python 与工具实现', pins(row[5], 5)),
      box('数据依赖', paragraph(row[7])),
      box('失败与保护', paragraph(row[8])),
    ]
    const delta = upgrades.get(id)
    for (const name of d.mainChecks[id] || []) {
      const link = `<a href="#evidence?tab=runs&amp;q=${encodeURIComponent(name)}">查看 ${esc(name)} 验证批次</a>`
      details.unshift(box('主线隔离验证 · ' + name, paragraph(runNotes.get(name)) + link, true))
    }
    if (d.observations[id]) {
      details.unshift(box('Rust 隔离探针 · APPEAR', paragraph(d.observations[id]), true))
    }
    if (d.orderObservations[id]) {
      details.unshift(box('Rust 隔离探针 · ORDER', paragraph(d.orderObservations[id]), true))
    }
    if (delta) {
      const verdict = delta[3] && delta[3] !== delta[4] ? ` · Rust ${delta[3]} → ${delta[4]}` : ''
      details.unshift(
        box(
          `本轮${delta[1]}${verdict}`,
          paragraph(delta[5]) +
            (delta[11] ? paragraph(delta[11]) : '') +
            (delta[6] ? paragraph('原流程　' + delta[6]) : '') +
            (delta[8] ? paragraph('原验收条件　' + delta[8]) : ''),
          true,
        ),
      )
    }
    const verdict = el(
      'div',
      'grid',
      box(
        'Rust 对照',
        statusBadge(row[9]) + paragraph(row[11]) + (row[10] !== '-' ? pins(row[10], 10) : ''),
      ) +
        box(
          '验收条件',
          paragraph(row[13]) +
            (reviewed.length ? el('div', 'proof', '待核实专项　' + esc(reviewed.join('、'))) : ''),
        ),
    )
    const chips = [
      ['综合', aggregate],
      ['主线及共享前端', main],
      ['Rust 基线测试', rust],
    ]
      .map(([label, result]) => el('span', 'badge', esc(label + ' · ' + result)))
      .join('')
    let evidence = el('div', 'pills', chips) + el('p', 'proof', esc(d.grade[aggregate]))
    evidence += suite
      .map(([p, i, runner, result, reverse, limit]) => {
        const src = p + ':' + i
        const role = runner
          ? runner
              .split('+')
              .map((name) => d.batches[name] || name)
              .join(' / ')
          : '未记录运行批次'
        return pin(
          src,
          (runner ? runner + ' · ' : '') +
            role +
            ' · ' +
            result +
            (reverse ? ' · 按用例反查' : '') +
            (limit ? ' · ' + limit : ''),
        )
      })
      .join('')
    const item = review.reviews[id]
    const links = [
      ...new Set([...row, item.assessment, item.proposal, item.test].join(' ').match(/F\d\d-\d{3,}/g) || []),
    ].filter((v) => v !== id && byId.has(v))
    const related = links.length ? el('h3', '', '关联功能') + refs(links.join(',')) : ''
    const actions = el(
      'div',
      'actions',
      (state.id
        ? '<button type="button" class="small" data-page="features">返回全部功能</button>'
        : goId(id, '定位单项 #' + id)) + optButton('同域功能', 'domain', id.slice(0, 3), false, 'small'),
    )
    const comparison = comparisonDetails(id)
    return (
      context +
      (state.page === 'review' ? comparison : '') +
      el('h3', '', '主线行为') +
      el('div', 'grid', details.join('')) +
      el('h3', '', '迁移判定') +
      verdict +
      (state.page === 'review' ? '' : comparison) +
      el('h3', '', '测试证据') +
      el('div', 'cell', evidence) +
      related +
      actions
    )
  }
  function tableDetails(i) {
    const { rows, head, refs: refColumns, wide } = d.tables[topic]
    const data = rows[i]
    return el(
      'div',
      'grid',
      head
        .map((label, col) => {
          const value = data[col]
          let detail = value === '' ? '—' : esc(value)
          if (refColumns.includes(col) && value) detail = refs(value)
          else if (typeof value === 'string' && /位置|使用点|Git blob|路径|处理器/.test(label))
            detail = code(value.replaceAll(';', '\n'))
          return field(label, detail, wide.includes(col))
        })
        .join(''),
    )
  }
  function fill(item) {
    const body = item.querySelector('.card-body')
    if (!body.childElementCount) {
      const i = Number(item.dataset.row)
      body.innerHTML = featurePage() ? featureDetails(d.rows[i]) : tableDetails(i)
    }
  }
  function results() {
    const total = Math.max(1, Math.ceil(matches.length / limit))
    state.n = Math.min(total, Math.max(1, state.n))
    const start = (state.n - 1) * limit
    const records = matches.slice(start, start + limit)
    $('content').innerHTML =
      records
        .map((i) => {
          const [title, info, tags, subtitle = ''] = entry(i)
          return `<details data-row="${i}"><summary>${el('div', 'summary-main', el('div', 'heading', title) + el('div', 'description', esc(info)) + subtitle)}${el('div', 'mini', tags)}</summary><div class="card-body"></div></details>`
        })
        .join('') ||
      el(
        'div',
        'empty',
        '<h2>没有匹配的记录</h2><p>试试更短的关键词，或取消部分筛选。</p><button type="button" class="small" data-clear>清除筛选</button>',
      )
    for (const item of $('content').querySelectorAll('details')) {
      item.addEventListener('toggle', () => {
        if (item.open) fill(item)
      })
      if (state.id || matches.length === 1) {
        fill(item)
        item.open = true
      }
    }
    const n = state.n
    const to = (label, page, disabled) =>
      `<button type="button" data-go="${page}" class="small" ${disabled ? 'disabled' : ''}>${label}</button>`
    $('pagination').hidden = total === 1
    $('pagination').innerHTML =
      to('首页', 1, n === 1) +
      to('上一页', n - 1, n === 1) +
      el('span', '', n + ' / ' + total) +
      to('下一页', n + 1, n === total) +
      to('末页', total, n === total)
  }
  function render({ head = true, scroll = false } = {}) {
    clearTimeout(timer)
    timer = undefined
    topic = state.tab
    if (head) updateHeader()
    filtered()
    results()
    persist()
    if (scroll) {
      $('content').focus({ preventScroll: true })
      const top = $('workspace').getBoundingClientRect().top + window.scrollY - 12
      window.scrollTo(0, Math.max(0, top))
    }
  }
  function sync() {
    clearTimeout(timer)
    state = fromHash()
    render()
  }
  function navigate(page, id = '') {
    const url = '#' + (id || page)
    if (location.hash === url) sync()
    else location.hash = url
    window.scrollTo(0, 0)
  }
  function reset() {
    const tab = state.tab
    state = {
      page: state.page,
      tab,
      domain: '',
      status: '',
      delta: '',
      priority: '',
      project: '',
      action: '',
      relation: '',
      focus: '',
      grade: '',
      source: '',
      kind: '',
      sub: '',
      q: '',
      n: 1,
      id: '',
    }
  }
  function filter(key, val) {
    clearTimeout(timer)
    if (key === 'tab') {
      reset()
      state.tab = val
    } else {
      state[key] = val
      state.n = 1
      state.id = ''
    }
    render()
  }
  function reviewLine(row) {
    const [id, domain, title] = row
    const item = review.reviews[id]
    const names = reviewProjects(item).map((k) => review.projects[k].name)
    const evidence = item.refs.map((ref) => {
      const { project, title, fact, scope } = review.sources[ref]
      return `${ref} ${review.projects[project].name} · ${title}｜${fact}｜${scope}`
    })
    const links = item.refs.flatMap((ref) => sourceLinks(ref).map(([, url]) => url))
    return [
      id,
      domain,
      title,
      row[10],
      d.meta[id][3],
      item.action,
      item.relation,
      names.join('、'),
      item.refs.join(','),
      item.assessment,
      item.proposal,
      item.test,
      evidence.join(' / '),
      links.join('; '),
      row[3],
      row[12],
      row[5],
      row[6],
      row[11],
      row[13],
      row[14],
    ]
  }
  function exportCsv() {
    const table = d.tables[topic]
    const head = state.page === 'review' ? review.head : featurePage() ? d.featureHead : table.head
    const related = (row, col) => {
      const values = locs(row[col], col)
      if (!values) return '无对应位置'
      return values.map((k) => k + (d.names[k] ? ' (' + d.names[k] + ')' : '')).join('; ')
    }
    const lines = matches.map((i) => {
      if (!featurePage()) return table.rows[i]
      const row = [...d.rows[i]]
      const id = row[0]
      for (const n of [4, 5, 10]) row[n] = related(row, n)
      row[12] = d.cases[id].map(([p, i]) => p + ':' + i).join('; ') || '无对应位置'
      row.splice(1, 0, stats.domain[id.slice(0, 3)].name)
      if (state.page === 'review') return reviewLine(row)
      const proof = d.cases[id]
        .map(
          ([p, i, key, outcome, reverse, limit]) =>
            p +
            ':' +
            i +
            ' ' +
            (key || '无批次') +
            ' ' +
            outcome +
            (reverse ? '（反查）' : '') +
            (limit ? ' · ' + limit : ''),
        )
        .join('; ')
      const [all, main, rs, priority] = d.meta[id]
      return [
        ...row,
        all,
        main,
        rs,
        proof || '无直接测试',
        priority,
        d.gaps.includes(d.rows[i][9]) ? '是' : '否',
        (d.special[id] || []).join('、'),
      ]
    })
    const quote = (v) => {
      let text = String(v)
      if (/^\s*[=+\-@＝＋－＠]/u.test(text)) text = "'" + text
      return '"' + text.replaceAll('"', '""') + '"'
    }
    const body = [head, ...lines].map((line) => line.map(quote).join(',')).join('\r\n') + '\r\n'
    const url = URL.createObjectURL(new Blob(['\uFEFF', body], { type: 'text/csv;charset=utf-8' }))
    const link = document.createElement('a')
    link.download = 'codex-rc-' + topic + '-' + lines.length + '.csv'
    link.href = url
    link.click()
    setTimeout(() => URL.revokeObjectURL(url), 5000)
  }
  $('q').addEventListener('input', (e) => {
    state.q = e.target.value
    state.id = ''
    state.n = 1
    clearTimeout(timer)
    timer = setTimeout(() => render({ head: false }), 80)
  })
  $('options').addEventListener('change', (event) => {
    const key = event.target.dataset.filter
    if (key) {
      filter(key, event.target.value)
      $('select-' + key)?.focus({ preventScroll: true })
    }
  })
  document.addEventListener('click', (event) => {
    const target = event.target.closest('button')
    if (!target) return
    const { page, id, key, val, go } = target.dataset
    if (page || id) {
      navigate(page || 'features', id)
      return
    }
    if (target.id === 'export') {
      if (timer !== undefined) render({ head: false })
      exportCsv()
      return
    }
    if (target.id === 'clear' || target.hasAttribute('data-clear')) {
      clearTimeout(timer)
      reset()
      render()
      $('q').focus({ preventScroll: true })
      return
    }
    if (go) {
      state.n = Number(go)
      render({ head: false, scroll: true })
      return
    }
    if (key) {
      const inside = target.closest('details')
      if (inside) reset()
      filter(key, val)
      if (inside) {
        $('workspace').scrollIntoView()
        return
      }
      const next = Array.from(document.querySelectorAll('[data-key]')).find(
        (el) => el.dataset.key === key && el.dataset.val === val,
      )
      next?.focus({ preventScroll: true })
    }
  })
  document.addEventListener('keydown', (e) => {
    if (e.isComposing || e.ctrlKey || e.metaKey || e.altKey) return
    if (e.key === '/' && !/INPUT|SELECT|TEXTAREA/.test(e.target.tagName)) {
      e.preventDefault()
      $('q').focus()
      $('q').select()
    }
    if (e.key === 'Escape') {
      const item = e.target.closest('details[open]')
      if (item) {
        item.open = false
        item.querySelector('summary').focus()
      } else if (document.activeElement === $('q') && state.q) {
        e.preventDefault()
        filter('q', '')
        $('q').focus()
      }
    }
  })
  $('skip').addEventListener('click', (e) => {
    e.preventDefault()
    $('content').focus()
  })
  window.addEventListener('hashchange', sync)
  sync()
})()
