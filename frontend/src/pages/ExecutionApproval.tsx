import React, { useState } from 'react';
import {
  Card,
  Table,
  Button,
  Space,
  Modal,
  Descriptions,
  Tag,
  message,
  Input,
  Select,
  Alert,
  Steps,
} from 'antd';
import {
  CheckCircleOutlined,
  CloseCircleOutlined,
  EyeOutlined,
  SearchOutlined,
} from '@ant-design/icons';
import type { ExecutionPlan, PlanStep } from '@/types';
import apiService from '@/services/api';

const { TextArea } = Input;

const ExecutionApproval: React.FC = () => {
  const [plans, setPlans] = useState<ExecutionPlan[]>([]);
  const [loading, setLoading] = useState(false);
  const [selectedPlan, setSelectedPlan] = useState<ExecutionPlan | null>(null);
  const [detailVisible, setDetailVisible] = useState(false);
  const [statusFilter, setStatusFilter] = useState<string>('pending');
  const [searchText, setSearchText] = useState('');
  const [approving, setApproving] = useState(false);
  const [approvalComment, setApprovalComment] = useState('');

  const fetchPlans = async () => {
    try {
      setLoading(true);
      const response = await apiService.getExecutionPlans({ pageSize: 100 });
      setPlans(response.items);
    } catch (error) {
      message.error('加载执行计划失败');
    } finally {
      setLoading(false);
    }
  };

  React.useEffect(() => {
    fetchPlans();
  }, []);

  const handleApprove = async (id: string, approved: boolean) => {
    if (approved && !approvalComment.trim()) {
      message.warning('请输入审批意见');
      return;
    }

    try {
      setApproving(true);
      await apiService.approveExecutionPlan(id, approved, approvalComment);
      message.success(approved ? '审批通过' : '审批拒绝');
      setDetailVisible(false);
      setApprovalComment('');
      fetchPlans();
    } catch (error) {
      message.error('审批操作失败');
    } finally {
      setApproving(false);
    }
  };

  const handleExecute = async (id: string) => {
    try {
      await apiService.executePlan(id);
      message.success('执行计划已启动');
      fetchPlans();
    } catch (error) {
      message.error('执行失败');
    }
  };

  const filteredPlans = plans.filter(plan => {
    const matchSearch = plan.instanceName.toLowerCase().includes(searchText.toLowerCase()) ||
      plan.description.toLowerCase().includes(searchText.toLowerCase());
    const matchStatus = statusFilter === 'all' || plan.status === statusFilter;
    return matchSearch && matchStatus;
  });

  const showDetails = (plan: ExecutionPlan) => {
    setSelectedPlan(plan);
    setDetailVisible(true);
  };

  const getStatusTag = (status: string) => {
    const statusMap: any = {
      pending: { color: 'orange', text: '待审批' },
      approved: { color: 'blue', text: '已批准' },
      executing: { color: 'purple', text: '执行中' },
      completed: { color: 'green', text: '已完成' },
      failed: { color: 'red', text: '失败' },
    };
    const { color, text } = statusMap[status] || { color: 'default', text: status };
    return <Tag color={color}>{text}</Tag>;
  };

  const columns: any[] = [
    {
      title: '计划 ID',
      dataIndex: 'id',
      key: 'id',
      width: 200,
      render: (text: string) => <code>{text.slice(0, 8)}...</code>,
    },
    {
      title: '实例名称',
      dataIndex: 'instanceName',
      key: 'instanceName',
      sorter: (a: ExecutionPlan, b: ExecutionPlan) => 
        a.instanceName.localeCompare(b.instanceName),
    },
    {
      title: '类型',
      dataIndex: 'type',
      key: 'type',
      width: 150,
      render: (type: string) => <Tag color="geekblue">{type}</Tag>,
    },
    {
      title: '描述',
      dataIndex: 'description',
      key: 'description',
      ellipsis: true,
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 120,
      render: (status: string) => getStatusTag(status),
      filters: [
        { text: '待审批', value: 'pending' },
        { text: '已批准', value: 'approved' },
        { text: '执行中', value: 'executing' },
        { text: '已完成', value: 'completed' },
        { text: '失败', value: 'failed' },
      ],
      onFilter: (value: any, record: ExecutionPlan) => record.status === value,
    },
    {
      title: '创建人',
      dataIndex: 'createdBy',
      key: 'createdBy',
      width: 120,
    },
    {
      title: '创建时间',
      dataIndex: 'createdAt',
      key: 'createdAt',
      width: 180,
      render: (time: string) => new Date(/Z|[+-]\d{2}:\d{2}$/.test(time) ? time : time + 'Z').toLocaleString('zh-CN'),
    },
    {
      title: '操作',
      key: 'action',
      width: 120,
      render: (_: any, record: ExecutionPlan) => (
        <Button
          type="link"
          size="small"
          icon={<EyeOutlined />}
          onClick={() => showDetails(record)}
        >
          查看
        </Button>
      ),
    },
  ];

  return (
    <div>
      <Card
        title="执行审批"
        extra={
          <Space>
            <Input
              placeholder="搜索执行计划..."
              prefix={<SearchOutlined />}
              style={{ width: 200 }}
              value={searchText}
              onChange={(e) => setSearchText(e.target.value)}
            />
            <Select
              style={{ width: 120 }}
              value={statusFilter}
              onChange={setStatusFilter}
              options={[
                { value: 'pending', label: '待审批' },
                { value: 'approved', label: '已批准' },
                { value: 'executing', label: '执行中' },
                { value: 'completed', label: '已完成' },
                { value: 'failed', label: '失败' },
                { value: 'all', label: '全部' },
              ]}
            />
          </Space>
        }
      >
        {/* 待审批提醒 */}
        {plans.filter(p => p.status === 'pending').length > 0 && (
          <Alert
            message={`${plans.filter(p => p.status === 'pending').length} 个待审批计划`}
            type="warning"
            showIcon
            style={{ marginBottom: 16 }}
          />
        )}

        <Table
          columns={columns}
          dataSource={filteredPlans}
          rowKey="id"
          loading={loading}
          pagination={{ pageSize: 10, showSizeChanger: true }}
        />
      </Card>

      {/* 审批详情弹窗 */}
      <Modal
        title="执行计划详情"
        open={detailVisible}
        onCancel={() => setDetailVisible(false)}
        footer={[
          <Button key="close" onClick={() => setDetailVisible(false)}>
            关闭
          </Button>,
          selectedPlan?.status === 'pending' && selectedPlan.steps?.some((s: any) => s.requiresApproval) && (
            <Button
              key="reject"
              danger
              onClick={() => handleApprove(selectedPlan.id, false)}
              loading={approving}
              icon={<CloseCircleOutlined />}
            >
              拒绝
            </Button>
          ),
          selectedPlan?.status === 'pending' && selectedPlan.steps?.some((s: any) => s.requiresApproval) && (
            <Button
              key="approve"
              type="primary"
              onClick={() => handleApprove(selectedPlan.id, true)}
              loading={approving}
              icon={<CheckCircleOutlined />}
            >
              批准
            </Button>
          ),
          selectedPlan?.status === 'approved' && (
            <Button
              key="execute"
              type="primary"
              onClick={() => handleExecute(selectedPlan.id)}
              icon={<CheckCircleOutlined />}
            >
              执行
            </Button>
          ),
        ]}
        width={900}
      >
        {selectedPlan && (
          <>
            <Descriptions bordered column={2} size="small">
              <Descriptions.Item label="计划 ID">{selectedPlan.id}</Descriptions.Item>
              <Descriptions.Item label="状态">{getStatusTag(selectedPlan.status)}</Descriptions.Item>
              <Descriptions.Item label="实例名称">{selectedPlan.instanceName}</Descriptions.Item>
              <Descriptions.Item label="类型">{selectedPlan.type}</Descriptions.Item>
              <Descriptions.Item label="创建人">{selectedPlan.createdBy}</Descriptions.Item>
              <Descriptions.Item label="创建时间">
                {(() => { const t = selectedPlan.createdAt; return new Date(/Z|[+-]\d{2}:\d{2}$/.test(t) ? t : t + 'Z').toLocaleString('zh-CN'); })()}
              </Descriptions.Item>
              {selectedPlan.approvedBy && (
                <>
                  <Descriptions.Item label="审批人">{selectedPlan.approvedBy}</Descriptions.Item>
                  <Descriptions.Item label="审批时间">
                    {selectedPlan.approvedAt && (() => { const t = selectedPlan.approvedAt; return new Date(/Z|[+-]\d{2}:\d{2}$/.test(t) ? t : t + 'Z').toLocaleString('zh-CN'); })()}
                  </Descriptions.Item>
                </>
              )}
              <Descriptions.Item label="描述" span={2}>
                {selectedPlan.description}
              </Descriptions.Item>
            </Descriptions>

            {/* 执行步骤 */}
            <Card type="inner" title="执行步骤" style={{ marginTop: 16 }}>
              <Steps
                direction="vertical"
                current={selectedPlan.status === 'completed' ? selectedPlan.steps.length : -1}
                items={selectedPlan.steps.map((step: PlanStep) => ({
                  title: step.name,
                  description: (
                    <div>
                      <div>{step.description}</div>
                      {step.command && (
                        <code style={{ 
                          display: 'block', 
                          marginTop: 4, 
                          padding: 4, 
                          background: '#f5f5f5',
                          borderRadius: 2,
                          fontSize: 12
                        }}>
                          {step.command}
                        </code>
                      )}
                      {step.rollback && (
                        <div style={{ color: '#ff4d4f', fontSize: 12, marginTop: 4 }}>
                          回滚：{step.rollback}
                        </div>
                      )}
                    </div>
                  ),
                }))}
              />
            </Card>

            {/* 审批意见 */}
            {selectedPlan.status === 'pending' && (
              <Card type="inner" title="审批意见" style={{ marginTop: 16 }}>
                <TextArea
                  rows={3}
                  placeholder="请输入审批意见（必填）"
                  value={approvalComment}
                  onChange={(e) => setApprovalComment(e.target.value)}
                />
              </Card>
            )}
          </>
        )}
      </Modal>
    </div>
  );
};

export default ExecutionApproval;