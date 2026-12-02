<template>
  <section class="page" data-module="drift-view">
    <header class="page-head">
      <div>
        <h2>漂移更正</h2>
        <p class="page-desc">
          把同一浮标的定位记录按时间呈现在同一视图：只有超过值班员填写偏移范围的测点才进入待办，
          在待办上办理漂移更正并生成办理单，一个漂移事件至多一项当前有效更正。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" data-testid="reload-drift" type="button" @click="reloadAll">刷新视图</button>
      </div>
    </header>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">当前偏移范围（米）</span>
        <strong class="stat-value">{{ config.offset_limit_m ?? '—' }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">定位待办（超范围未办结）</span>
        <strong class="stat-value">{{ todos.length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">在册浮标</span>
        <strong class="stat-value">{{ groups.length }}</strong>
      </article>
    </div>

    <form class="analysis-form" @submit.prevent="saveThreshold">
      <label>
        偏移范围（米）
        <input v-model.number="thresholdInput" data-testid="threshold-input" type="number" min="0" step="1" required />
      </label>
      <button class="btn primary" data-testid="save-threshold" type="submit" :disabled="savingThreshold">
        {{ savingThreshold ? '保存中…' : '保存偏移范围' }}
      </button>
      <span class="page-desc">值班员填写；只有偏移米数严格大于该范围的测点才进入定位待办。</span>
    </form>

    <h3>定位待办（真实筛选依据）</h3>
    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th>测点编号</th><th>浮标编号</th><th>定位时间</th><th>偏移米数</th>
          <th>测点类型</th><th>漂移事件</th><th>当前状态</th><th>办理入口</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in todos" :key="`todo-${row.id}`" :data-testid="`todo-row-${row.id}`">
          <td>{{ row['测点编号'] }}</td>
          <td>{{ row['浮标编号'] }}</td>
          <td>{{ row['定位时间'] }}</td>
          <td :class="exceeds(row) ? 'error-text' : ''">{{ row['偏移米数'] }}</td>
          <td>{{ row['测点类型'] }}</td>
          <td>{{ row['漂移事件'] || '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button class="link" type="button" :data-testid="`open-correct-${row.id}`" @click="openCorrect(row)">
              办理漂移更正
            </button>
            <button class="link" type="button" :data-testid="`review-${row.id}`" @click="reviewPoint(row)">
              人工复核
            </button>
          </td>
        </tr>
        <tr v-if="!todos.length">
          <td colspan="8" class="empty-state">当前没有超过偏移范围的待办测点</td>
        </tr>
      </tbody>
    </table></div>

    <h3>浮标测点时间线（人工复核旧测点与后到测点分别保留）</h3>
    <div v-for="group in groups" :key="group['浮标编号']" class="timeline-card" :data-testid="`timeline-${group['浮标编号']}`">
      <div class="timeline-head">
        <strong>浮标 {{ group['浮标编号'] }}</strong>
        <span class="page-desc">
          漂移事件 {{ group['漂移事件'] || '—' }} ｜ 偏移范围 {{ group['偏移范围米'] }} 米 ｜
          当前有效更正单 {{ group['当前有效更正单'] || '无' }}
        </span>
        <button class="btn" type="button" :data-testid="`correct-buoy-${group['浮标编号']}`" @click="openCorrectBuoy(group)">
          办理漂移更正
        </button>
      </div>
      <ol class="point-list">
        <li v-for="point in group['测点']" :key="point.id" class="point-item" :data-status="String(point.status)">
          <span class="point-time">{{ point['定位时间'] }}</span>
          <span class="point-tag">{{ point['测点类型'] }}</span>
          <span>{{ point['测点编号'] }}</span>
          <span>偏移 {{ point['偏移米数'] }} 米</span>
          <span :class="exceeds(point) ? 'error-text' : ''">
            {{ exceeds(point) ? `超范围（>${group['偏移范围米']}米）` : '范围内' }}
          </span>
          <span>状态：{{ point.status }}</span>
          <span v-if="point['关联更正单']">更正单：{{ point['关联更正单'] }}</span>
          <span v-if="point['办理结果']" class="page-desc">{{ point['办理结果'] }}</span>
        </li>
      </ol>
    </div>

    <div v-if="showCorrect" class="modal-backdrop" data-testid="correct-modal">
      <form class="modal" @submit.prevent="submitCorrect">
        <h3>办理漂移更正：浮标 {{ correctForm.浮标编号 }}</h3>
        <p class="page-desc">
          将按定位时间汇总该浮标全部可用测点，生成漂移更正办理单；
          同一漂移事件已有待办或已生效更正单时会被拒绝。
        </p>
        <label class="create-field">
          <span>漂移事件（留空则取测点登记的事件）</span>
          <input v-model="correctForm.漂移事件" data-testid="correct-event" placeholder="如 B9-D01" />
        </label>
        <label class="create-field">
          <span>负责人</span>
          <input v-model="correctForm.负责人" data-testid="correct-owner" />
        </label>
        <label class="create-field">
          <span>附注</span>
          <input v-model="correctForm.附注" data-testid="correct-note" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCorrect = false">取消</button>
          <button class="btn primary" data-testid="submit-correct" type="submit" :disabled="submitting">
            {{ submitting ? '提交中…' : '生成办理单' }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ todos.length }} 条定位待办、{{ groups.length }} 个浮标的可用记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { createEntry, runAction as applyAction } from '@/api/backend-service'
import { driftApi, type DriftConfig, type TimelineGroup, type TodoPoint } from '@/api/drift'
import type { EntryRow } from '@/data/types'

const config = ref<DriftConfig>({ offset_limit_m: null })
const todos = ref<TodoPoint[]>([])
const groups = ref<TimelineGroup[]>([])
const thresholdInput = ref<number>(15)
const savingThreshold = ref(false)
const showCorrect = ref(false)
const submitting = ref(false)
const errorMessage = ref('')
const correctForm = ref<{ 浮标编号: string; 漂移事件: string; 负责人: string; 附注: string }>({
  浮标编号: '', 漂移事件: '', 负责人: '', 附注: '',
})

function exceeds(row: EntryRow | TodoPoint): boolean {
  const value = Number(row['偏移米数'])
  const limit = Number(config.value.offset_limit_m ?? 0)
  return Number.isFinite(value) && value > limit
}

async function reloadAll() {
  errorMessage.value = ''
  try {
    const [cfg, todoPayload, timeline] = await Promise.all([
      driftApi.getConfig(),
      driftApi.getTodos(),
      driftApi.getTimeline(),
    ])
    config.value = cfg
    thresholdInput.value = Number(cfg.offset_limit_m ?? 15)
    todos.value = todoPayload.items
    groups.value = timeline.groups
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '漂移更正视图读取失败'
  }
}

async function saveThreshold() {
  savingThreshold.value = true
  errorMessage.value = ''
  try {
    const result = await driftApi.updateConfig(Number(thresholdInput.value))
    if (!result.ok) throw new Error(result.message)
    await reloadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '偏移范围保存失败'
  } finally {
    savingThreshold.value = false
  }
}

function openCorrect(row: TodoPoint) {
  correctForm.value = {
    浮标编号: String(row['浮标编号']),
    漂移事件: String(row['漂移事件'] ?? ''),
    负责人: '',
    附注: '',
  }
  errorMessage.value = ''
  showCorrect.value = true
}

function openCorrectBuoy(group: TimelineGroup) {
  correctForm.value = {
    浮标编号: group['浮标编号'],
    漂移事件: group['漂移事件'] ?? '',
    负责人: '',
    附注: '',
  }
  errorMessage.value = ''
  showCorrect.value = true
}

async function submitCorrect() {
  submitting.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry('drift', {
      浮标编号: correctForm.value.浮标编号,
      漂移事件: correctForm.value.漂移事件,
      负责人: correctForm.value.负责人,
      附注: correctForm.value.附注,
    })
    if (!result.ok) throw new Error(result.message)
    showCorrect.value = false
    await reloadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '办理单生成失败'
  } finally {
    submitting.value = false
  }
}

async function reviewPoint(row: TodoPoint) {
  errorMessage.value = ''
  try {
    const result = await applyAction('position', Number(row.id), '人工复核')
    if (!result.ok) throw new Error(result.message)
    await reloadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '人工复核失败'
  }
}

onMounted(reloadAll)
</script>
