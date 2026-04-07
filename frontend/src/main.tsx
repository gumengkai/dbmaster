import React from 'react';
import ReactDOM from 'react-dom/client';
import { BrowserRouter, Routes, Route } from 'react-router-dom';
import { ConfigProvider } from 'antd';
import zhCN from 'antd/locale/zh_CN';
import MainLayout from '@/layout/MainLayout';
import Dashboard from '@/pages/Dashboard';
import Instances from '@/pages/Instances';
import InstanceDetail from '@/pages/InstanceDetail';
import Incidents from '@/pages/Incidents';
import ExecutionApproval from '@/pages/ExecutionApproval';
import KnowledgeBase from '@/pages/KnowledgeBase';
import SlowQueries from '@/pages/SlowQueries';
import Skills from '@/pages/Skills';
import '@/styles/global.css';

const App: React.FC = () => {
  return (
    <ConfigProvider locale={zhCN}>
      <BrowserRouter>
        <Routes>
          <Route path="/" element={<MainLayout><Dashboard /></MainLayout>} />
          <Route path="/instances" element={<MainLayout><Instances /></MainLayout>} />
          <Route path="/instances/:id" element={<MainLayout><InstanceDetail /></MainLayout>} />
          <Route path="/slow-queries" element={<MainLayout><SlowQueries /></MainLayout>} />
          <Route path="/incidents" element={<MainLayout><Incidents /></MainLayout>} />
          <Route path="/approvals" element={<MainLayout><ExecutionApproval /></MainLayout>} />
          <Route path="/knowledge" element={<MainLayout><KnowledgeBase /></MainLayout>} />
          <Route path="/skills" element={<MainLayout><Skills /></MainLayout>} />
        </Routes>
      </BrowserRouter>
    </ConfigProvider>
  );
};

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
