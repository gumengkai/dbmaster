import React from 'react';
import { Tag } from 'antd';

interface Props {
  score: number;
  showLabel?: boolean;
}

const HealthScore: React.FC<Props> = ({ score, showLabel = true }) => {
  let color = 'success';
  let text = '健康';

  if (score < 60) {
    color = 'error';
    text = '严重';
  } else if (score < 80) {
    color = 'warning';
    text = '警告';
  }

  return (
    <Tag color={color}>
      {score}分 {showLabel && text}
    </Tag>
  );
};

export default HealthScore;