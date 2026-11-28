/** 纯前端数据层的公共类型：与全栈版后端返回的结构保持一致，换回后端时页面不用改。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  /** 登记弹窗里必须填写的字段；缺省时按 fields 全选。 */
  requiredFields?: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  metrics: string[]
}

export type AliquotCertificate = {
  id: number
  凭据编号: string
  母样id: number
  母样样本编号: string
  送检编号: string
  领取量: number
  单位: string
  领用组: string
  用途: string
  status: string
  签发人: string
  签发时间: string
  签发时母样余量: number
  签发时留样量: number
  签发后母样余量: number
  接管人?: string
  发放人?: string
  发放时间?: string
}

export type AliquotAvailability = {
  ok: boolean
  message?: string
  母样id: number
  样本编号: string
  来源个体: string
  母样余量: number
  留样量: number
  可领用量: number
  已签出总量: number
  留样线满足: boolean
  状态: string
}

export type AliquotReceipt = {
  ok: boolean
  结论: string
  可继续实验: boolean
  未获配?: boolean
  重复提交: boolean
  本次扣减量: number
  message: string
  凭据: AliquotCertificate | null
  母样?: Record<string, string | number | boolean>
  申请量?: number
  原领取量?: number
  已签出总量?: number
  剩余可领用量?: number
  下次受理?: { 可受理量: number; 需补足: number; 说明: string }
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
