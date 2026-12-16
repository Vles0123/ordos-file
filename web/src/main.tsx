import { createRoot } from 'react-dom/client'
import {Component, type ReactNode} from 'react'
import { AlertCircle, RotateCw } from 'lucide-react'
import './base.css'
import {Brand,Button} from './ui'
import App from './App'
class Boundary extends Component<{children:ReactNode},{error:boolean}>{
  state={error:false}
  static getDerivedStateFromError(){return {error:true}}
  render(){
    if(this.state.error)return <div className="nx-reload panel"><Brand/><h2><AlertCircle size={18}/> 页面遇到问题</h2><p>请重新回到工作台。未保存的编辑内容可能需要重新填写。</p><Button icon={RotateCw} onClick={()=>location.replace('/')} variant="primary">重新加载</Button></div>
    return this.props.children
  }
}
createRoot(document.getElementById('root')!).render(<Boundary><App/></Boundary>)
