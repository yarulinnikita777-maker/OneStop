import './polyfills';
import React from 'react';
import {createRoot} from 'react-dom/client';
import {TonConnectUIProvider} from '@tonconnect/ui-react';
import App from './App';
import './style.css';
import {captureClientException} from './posthog-monitoring';

class AppErrorBoundary extends React.Component<React.PropsWithChildren, {failed:boolean; message:string}> {
  state={failed:false,message:''};
  static getDerivedStateFromError(error:unknown) {
    return {failed:true,message:error instanceof Error?error.message:'Unknown application error'};
  }
  componentDidCatch(error:unknown, info:React.ErrorInfo) {
    console.error('OneStop Mini App render failure',error,info.componentStack);
    captureClientException(error, 'react-error-boundary');
  }
  render() {
    if(this.state.failed) return <div style={{minHeight:'100vh',padding:'32px 22px',background:'#f5f5f7',color:'#17181b',fontFamily:'-apple-system,BlinkMacSystemFont,sans-serif'}}>
      <h2 style={{fontSize:24}}>OneStop Auction</h2>
      <p>Не удалось загрузить интерфейс приложения.</p>
      <p style={{fontSize:13,color:'#666'}}>{this.state.message}</p>
      <button style={{padding:'12px 18px',border:0,borderRadius:12,background:'#17181b',color:'#fff'}} onClick={()=>window.location.reload()}>Перезагрузить</button>
    </div>;
    return this.props.children;
  }
}
function BootReady({children}:{children:React.ReactNode}) {
  React.useEffect(()=>{(window as any).__onestopAppMounted?.();},[]);
  return <>{children}</>;
}
const manifestUrl=import.meta.env.VITE_TON_MANIFEST_URL || window.location.origin+'/tonconnect-manifest.json';
window.addEventListener('error',(event)=>captureClientException(event.error || new Error(event.message || 'Window error'),'window-error'));
window.addEventListener('unhandledrejection',(event)=>captureClientException(event.reason,'unhandled-rejection'));
const root=createRoot(document.getElementById('root')!);
root.render(<React.StrictMode><AppErrorBoundary><TonConnectUIProvider manifestUrl={manifestUrl}><BootReady><App/></BootReady></TonConnectUIProvider></AppErrorBoundary></React.StrictMode>);
