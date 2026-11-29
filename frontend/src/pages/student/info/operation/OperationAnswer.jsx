import MatchQuestion from './MatchQuestion.jsx'
import ChoiceMatchQuestion from './ChoiceMatchQuestion.jsx'
import OrderQuestion from './OrderQuestion.jsx'

// 题型分发：选择类（choice / single_choice）由 QuizPage 用原有选项按钮渲染，
// 这里只处理后三种需要交互的操作题。
export default function OperationAnswer({ item, value, onChange, disabled = false }) {
  if (!item) return null
  if (item.kind === 'match') {
    return <MatchQuestion item={item} value={value} onChange={onChange} disabled={disabled} />
  }
  if (item.kind === 'choice_match') {
    return <ChoiceMatchQuestion item={item} value={value} onChange={onChange} disabled={disabled} />
  }
  if (item.kind === 'order') {
    return <OrderQuestion item={item} value={value} onChange={onChange} disabled={disabled} />
  }
  return null
}
