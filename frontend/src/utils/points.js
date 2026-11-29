/** 分块卷面分的纯函数工具，口径与后端 info_tech/quiz_snapshot.py 一致。 */

export const CHOICE_POINTS_DEFAULT = 2

export const roundPoint = value => Math.round(value * 10) / 10

export const formatPoints = value => (Number.isFinite(value) ? roundPoint(value) : 0)

/**
 * 按权重等比分配总分，保证各项之和恰好等于 total。
 * 权重全为 0 时按等权处理；四舍五入的尾差补给权重最大的一项。
 */
export function allocatePoints(weights, total) {
  if (!weights.length) return []
  const clean = weights.map(weight => Math.max(0, Number(weight) || 0))
  const sum = clean.reduce((acc, value) => acc + value, 0)
  const useWeights = sum > 0 ? clean : clean.map(() => 1)
  const useSum = sum > 0 ? sum : clean.length
  const allocated = useWeights.map(weight => roundPoint(total * weight / useSum))
  const drift = roundPoint(total - allocated.reduce((acc, value) => acc + value, 0))
  if (drift) {
    let target = 0
    useWeights.forEach((weight, index) => {
      if (weight >= useWeights[target]) target = index
    })
    allocated[target] = roundPoint(allocated[target] + drift)
  }
  return allocated
}
