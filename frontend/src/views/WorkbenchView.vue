<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table>

    <div v-if="meta.key === 'genetic_sample'" class="aliquot-panel" data-testid="aliquot-panel">
      <header class="aliquot-head">
        <div>
          <h3>分样领用凭据</h3>
          <p class="page-desc">按原样余量核定：可领用量 = 母样余量 - 留样量，凭据只能用于对应的实物母样。</p>
        </div>
        <button class="btn" type="button" data-testid="aliquot-refresh" @click="reloadAliquots">
          刷新凭据
        </button>
      </header>

      <div class="aliquot-grid">
        <form class="aliquot-form" data-testid="aliquot-form" @submit.prevent="submitAliquot">
          <label>
            <span>母样</span>
            <select v-model.number="aliquotForm.sample_id" data-testid="aliquot-sample" required>
              <option :value="0" disabled>选择实物母样</option>
              <option v-for="row in rows" :key="String(row.id)" :value="Number(row.id)">
                #{{ row.id }} {{ row['样本编号'] }}（余 {{ row['母样余量'] ?? '—' }} / 留 {{ row['留样量'] ?? '—' }} 毫升）
              </option>
            </select>
          </label>
          <label>
            <span>送检编号</span>
            <input v-model="aliquotForm.submission_no" data-testid="aliquot-submission" placeholder="同一送检编号只扣一次" required />
          </label>
          <label>
            <span>领取量（毫升）</span>
            <input v-model.number="aliquotForm.amount" data-testid="aliquot-amount" type="number" min="0.1" step="0.1" required />
          </label>
          <label>
            <span>领用组</span>
            <input v-model="aliquotForm.team" data-testid="aliquot-team" placeholder="申请团队" />
          </label>
          <div class="aliquot-actions">
            <button class="btn ghost" type="button" data-testid="aliquot-check" @click="checkAvailability">
              核定可领用量
            </button>
            <button class="btn primary" type="submit" data-testid="aliquot-submit" :disabled="aliquotSubmitting">
              {{ aliquotSubmitting ? '核定中…' : '提交分样申请' }}
            </button>
          </div>
        </form>

        <aside v-if="availability" class="aliquot-card" data-testid="aliquot-availability">
          <strong>{{ availability.样本编号 }}</strong>
          <p>母样余量 {{ availability.母样余量 }} 毫升 · 留样量 {{ availability.留样量 }} 毫升</p>
          <p>可领用量 <b>{{ availability.可领用量 }}</b> 毫升 · 已签出 {{ availability.已签出总量 }} 毫升</p>
          <p :class="availability.留样线满足 ? 'ok-text' : 'error-text'">
            {{ availability.留样线满足 ? '留样线满足' : '留样线已被击穿' }}
          </p>
        </aside>
      </div>

      <div v-if="receipt" class="aliquot-receipt" data-testid="aliquot-receipt" :data-ok="String(receipt.ok)">
        <p class="receipt-title">
          本次回执：{{ receipt.结论 }}
          <span v-if="receipt.重复提交" class="tag">重复提交，未重复扣减</span>
        </p>
        <p>{{ receipt.message }}</p>
        <p v-if="receipt.凭据">
          凭据 <b>{{ receipt.凭据.凭据编号 }}</b> · 母样 #{{ receipt.凭据.母样id }}
          {{ receipt.凭据.母样样本编号 }} · 领取 {{ receipt.凭据.领取量 }} 毫升 ·
          签发时余量 {{ receipt.凭据.签发时母样余量 }} / 留样 {{ receipt.凭据.签发时留样量 }} 毫升
        </p>
        <p v-if="receipt.下次受理">
          下次受理：可受理 {{ receipt.下次受理.可受理量 }} 毫升，需补足 {{ receipt.下次受理.需补足 }} 毫升
        </p>
        <p v-if="receipt.剩余可领用量 !== undefined">签发后剩余可领用量 {{ receipt.剩余可领用量 }} 毫升</p>
      </div>

      <table class="data-table aliquot-table">
        <thead>
          <tr>
            <th>凭据编号</th><th>母样</th><th>送检编号</th><th>领取量</th><th>领用组</th>
            <th>签发快照</th><th>状态</th><th>库管操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="cert in certificates" :key="cert.id" :data-testid="`aliquot-${cert.凭据编号}`">
            <td>{{ cert.凭据编号 }}</td>
            <td>#{{ cert.母样id }} {{ cert.母样样本编号 }}</td>
            <td>{{ cert.送检编号 }}</td>
            <td>{{ cert.领取量 }} {{ cert.单位 }}</td>
            <td>{{ cert.领用组 }}</td>
            <td>余 {{ cert.签发时母样余量 }} / 留 {{ cert.签发时留样量 }} → {{ cert.签发后母样余量 }}</td>
            <td>{{ cert.status }}</td>
            <td class="row-actions">
              <button
                v-if="cert.status === '待发放'"
                class="link"
                type="button"
                :data-testid="`aliquot-takeover-${cert.凭据编号}`"
                @click="takeoverCertificate(cert)"
              >
                库管接管
              </button>
              <button
                v-if="cert.status === '待发放'"
                class="link"
                type="button"
                :data-testid="`aliquot-release-${cert.凭据编号}`"
                @click="releaseCertificate(cert)"
              >
                确认发放
              </button>
              <span v-else>—</span>
            </td>
          </tr>
          <tr v-if="!certificates.length">
            <td colspan="8" class="empty-state">暂无分样领用凭据</td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in createFields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="isRequiredField(field)" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createEntry,
  downloadEntries,
  listAliquots,
  listEntries,
  loadAliquotAvailability,
  moduleMeta,
  releaseAliquot,
  runAction as applyAction,
  submitAliquotRequest,
  takeoverAliquot,
} from '@/api/backend-service'
import type {
  AliquotAvailability,
  AliquotCertificate,
  AliquotReceipt,
  EntryRow,
} from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const createFields = meta.fields
const requiredFields = computed(() => new Set(meta.requiredFields ?? meta.fields))
const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === meta.statuses[meta.statuses.length - 1]).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

// 分样领用凭据：只在遗传样本页出现。
const certificates = ref<AliquotCertificate[]>([])
const availability = ref<AliquotAvailability | null>(null)
const receipt = ref<AliquotReceipt | null>(null)
const aliquotSubmitting = ref(false)
const aliquotForm = ref({
  sample_id: 0,
  submission_no: '',
  amount: 1,
  team: '',
})

function isRequiredField(field: string): boolean {
  return requiredFields.value.has(field)
}

async function reloadAliquots() {
  if (meta.key !== 'genetic_sample') return
  const payload = await listAliquots()
  certificates.value = payload.items
}

async function checkAvailability() {
  errorMessage.value = ''
  try {
    availability.value = await loadAliquotAvailability(aliquotForm.value.sample_id)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '分样核定失败'
  }
}

async function submitAliquot() {
  aliquotSubmitting.value = true
  errorMessage.value = ''
  try {
    receipt.value = await submitAliquotRequest({
      sample_id: aliquotForm.value.sample_id,
      submission_no: aliquotForm.value.submission_no,
      amount: aliquotForm.value.amount,
      team: aliquotForm.value.team,
    })
    if (receipt.value.母样) {
      availability.value = await loadAliquotAvailability(aliquotForm.value.sample_id)
    }
    await Promise.all([reload(), reloadAliquots()])
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '分样申请失败'
  } finally {
    aliquotSubmitting.value = false
  }
}

async function takeoverCertificate(cert: AliquotCertificate) {
  errorMessage.value = ''
  try {
    const result = await takeoverAliquot(cert.id, '库管值班')
    await reloadAliquots()
    receipt.value = {
      ok: true,
      结论: '库管已接管',
      可继续实验: true,
      重复提交: false,
      本次扣减量: 0,
      message: result.message,
      凭据: result.certificate,
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '接管分样失败'
  }
}

async function releaseCertificate(cert: AliquotCertificate) {
  errorMessage.value = ''
  try {
    const result = await releaseAliquot(cert.id, '库管值班')
    await reloadAliquots()
    receipt.value = {
      ok: true,
      结论: '分样已发放',
      可继续实验: true,
      重复提交: false,
      本次扣减量: 0,
      message: result.message,
      凭据: result.certificate,
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '发放分样失败'
  }
}

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

async function reload() {
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(async () => {
  await reload()
  if (meta.key === 'genetic_sample') {
    try {
      await reloadAliquots()
    } catch (error) {
      errorMessage.value = error instanceof Error ? error.message : '分样凭据读取失败'
    }
  }
})
</script>
