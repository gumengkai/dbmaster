import React from 'react';
import { Spin } from 'antd';

interface Props {
  loading?: boolean;
  children: React.ReactNode;
}

const LoadingWrapper: React.FC<Props> = ({ loading = false, children }) => {
  if (!loading) {
    return <>{children}</>;
  }

  return (
    <div style={{ 
      display: 'flex', 
      alignItems: 'center', 
      justifyContent: 'center', 
      minHeight: 200 
    }}>
      <Spin size="large" tip="加载中..." />
    </div>
  );
};

export default LoadingWrapper;