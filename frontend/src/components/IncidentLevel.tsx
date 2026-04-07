import React from 'react';
import { Tag } from 'antd';

interface Props {
  level: 'critical' | 'warning' | 'info';
  showText?: boolean;
}

const IncidentLevel: React.FC<Props> = ({ level, showText = true }) => {
  const config = {
    critical: { color: 'red', text: '严重' },
    warning: { color: 'orange', text: '警告' },
    info: { color: 'blue', text: '提示' },
  };

  const { color, text } = config[level];

  return (
    <Tag color={color} style={{ fontWeight: 'bold' }}>
      {level.toUpperCase()} {showText && `(${text})`}
    </Tag>
  );
};

export default IncidentLevel;