import React, { useState, useEffect, useCallback } from 'react';
import {
  Layout, List, Input, Select, Button, Tag, Typography, Space,
  Tabs, message, Popconfirm, Form, Modal, Empty, Spin,
} from 'antd';
import {
  PlusOutlined, DeleteOutlined, SaveOutlined, EditOutlined, EyeOutlined,
} from '@ant-design/icons';
import { skillsApi, SkillDoc } from '@/services/api';

const { Sider, Content } = Layout;
const { Title, Text } = Typography;
const { TextArea } = Input;

const CATEGORY_COLOR: Record<string, string> = {
  diagnosis: 'blue',
  inspection: 'green',
  execution: 'orange',
  perception: 'purple',
};

const DEFAULT_TEMPLATE = `---
name: new_skill
version: "1.0"
category: diagnosis
tags: []
applicable_conditions:
  - 条件1
related_tools:
  - slow_query_analyzer
---

## 症状描述
描述触发场景

## 诊断步骤
1. 调用工具收集数据
2. 分析结果

## 修复思路
描述修复方案
`;

const Skills: React.FC = () => {
  const [docs, setDocs] = useState<SkillDoc[]>([]);
  const [loading, setLoading] = useState(false);
  const [selected, setSelected] = useState<SkillDoc | null>(null);
  const [editContent, setEditContent] = useState('');
  const [activeTab, setActiveTab] = useState<'edit' | 'preview'>('edit');
  const [saving, setSaving] = useState(false);
  const [search, setSearch] = useState('');
  const [categoryFilter, setCategoryFilter] = useState<string>('');
  const [createModalOpen, setCreateModalOpen] = useState(false);
  const [newName, setNewName] = useState('');
  const [creating, setCreating] = useState(false);

  const loadDocs = useCallback(async () => {
    setLoading(true);
    try {
      const data = await skillsApi.list();
      setDocs(data);
    } catch {
      message.error('加载 Skill 列表失败');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { loadDocs(); }, [loadDocs]);

  const handleSelect = (doc: SkillDoc) => {
    setSelected(doc);
    setEditContent(doc.raw_content || doc.body || '');
    setActiveTab('edit');
  };

  const handleSave = async () => {
    if (!selected) return;
    setSaving(true);
    try {
      await skillsApi.update(selected.name, editContent);
      message.success('保存成功');
      const refreshed = await skillsApi.list();
      setDocs(refreshed);
      const updated = refreshed.find(d => d.name === selected.name);
      if (updated) {
        setSelected(updated);
        setEditContent(updated.raw_content || updated.body || '');
      }
    } catch {
      message.error('保存失败');
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (name: string) => {
    try {
      await skillsApi.delete(name);
      message.success('删除成功');
      if (selected?.name === name) {
        setSelected(null);
        setEditContent('');
      }
      await loadDocs();
    } catch {
      message.error('删除失败');
    }
  };

  const handleCreate = async () => {
    if (!newName.trim()) {
      message.warning('请输入 Skill 名称');
      return;
    }
    setCreating(true);
    try {
      const content = DEFAULT_TEMPLATE.replace('name: new_skill', `name: ${newName.trim()}`);
      await skillsApi.create(newName.trim(), content);
      message.success('创建成功');
      setCreateModalOpen(false);
      setNewName('');
      const refreshed = await skillsApi.list();
      setDocs(refreshed);
      const created = refreshed.find(d => d.name === newName.trim());
      if (created) {
        setSelected(created);
        setEditContent(created.raw_content || created.body || '');
      }
    } catch (err: any) {
      message.error(err?.response?.data?.error || '创建失败');
    } finally {
      setCreating(false);
    }
  };

  const filtered = docs.filter(d => {
    const matchSearch = !search ||
      d.name.includes(search) ||
      d.tags.some(t => t.includes(search)) ||
      d.applicable_conditions.some(c => c.includes(search));
    const matchCat = !categoryFilter || d.category === categoryFilter;
    return matchSearch && matchCat;
  });

  const categories = Array.from(new Set(docs.map(d => d.category)));

  return (
    <Layout style={{ height: '100%', background: '#fff' }}>
      {/* ── 左侧列表 ── */}
      <Sider
        width={280}
        theme="light"
        style={{ borderRight: '1px solid #f0f0f0', height: '100%', overflow: 'auto' }}
      >
        <div style={{ padding: '12px 12px 0' }}>
          <Space style={{ width: '100%', marginBottom: 8 }} direction="vertical" size={8}>
            <Input.Search
              placeholder="搜索 Skill"
              value={search}
              onChange={e => setSearch(e.target.value)}
              size="small"
            />
            <Select
              style={{ width: '100%' }}
              placeholder="全部分类"
              allowClear
              size="small"
              value={categoryFilter || undefined}
              onChange={(v: string | undefined) => setCategoryFilter(v || '')}
              options={categories.map(c => ({ label: c, value: c }))}
            />
            <Button
              type="primary"
              icon={<PlusOutlined />}
              size="small"
              block
              onClick={() => setCreateModalOpen(true)}
            >
              新建 Skill
            </Button>
          </Space>
        </div>
        <Spin spinning={loading}>
          <List
            dataSource={filtered}
            renderItem={doc => (
              <List.Item
                style={{
                  cursor: 'pointer',
                  padding: '10px 12px',
                  background: selected?.name === doc.name ? '#e6f4ff' : 'transparent',
                  borderLeft: selected?.name === doc.name ? '3px solid #1890ff' : '3px solid transparent',
                }}
                onClick={() => handleSelect(doc)}
              >
                <div style={{ width: '100%' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <Text strong style={{ fontSize: 13 }}>{doc.name}</Text>
                    <Tag color={CATEGORY_COLOR[doc.category] || 'default'} style={{ fontSize: 11 }}>
                      {doc.category}
                    </Tag>
                  </div>
                  <div style={{ marginTop: 4 }}>
                    {(doc.tags || []).slice(0, 3).map(t => (
                      <Tag key={t} style={{ fontSize: 11, marginBottom: 2 }}>{t}</Tag>
                    ))}
                  </div>
                </div>
              </List.Item>
            )}
            locale={{ emptyText: <Empty description="暂无 Skill" image={Empty.PRESENTED_IMAGE_SIMPLE} /> }}
          />
        </Spin>
      </Sider>

      {/* ── 右侧编辑区 ── */}
      <Content style={{ padding: 24, overflow: 'auto' }}>
        {selected ? (
          <>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
              <Title level={4} style={{ margin: 0 }}>{selected.name}</Title>
              <Space>
                <Button
                  type="primary"
                  icon={<SaveOutlined />}
                  loading={saving}
                  onClick={handleSave}
                >
                  保存
                </Button>
                <Popconfirm
                  title={`确定删除 Skill "${selected.name}" 吗？`}
                  onConfirm={() => handleDelete(selected.name)}
                  okText="删除"
                  cancelText="取消"
                >
                  <Button danger icon={<DeleteOutlined />}>删除</Button>
                </Popconfirm>
              </Space>
            </div>

            <div style={{ marginBottom: 12 }}>
              <Space wrap>
                <Text type="secondary">关联工具：</Text>
                {(selected.related_tools || []).map(t => (
                  <Tag key={t} color="geekblue">{t}</Tag>
                ))}
              </Space>
            </div>

            <Tabs
              activeKey={activeTab}
              onChange={k => setActiveTab(k as 'edit' | 'preview')}
              items={[
                {
                  key: 'edit',
                  label: <><EditOutlined /> 编辑</>,
                  children: (
                    <TextArea
                      value={editContent}
                      onChange={e => setEditContent(e.target.value)}
                      rows={28}
                      style={{ fontFamily: 'monospace', fontSize: 13 }}
                      placeholder="输入 Markdown 内容（含 frontmatter）"
                    />
                  ),
                },
                {
                  key: 'preview',
                  label: <><EyeOutlined /> 预览</>,
                  children: (
                    <div
                      style={{
                        border: '1px solid #f0f0f0',
                        borderRadius: 4,
                        padding: '16px 24px',
                        minHeight: 400,
                        background: '#fafafa',
                        whiteSpace: 'pre-wrap',
                        fontFamily: 'monospace',
                        fontSize: 13,
                        lineHeight: 1.7,
                      }}
                    >
                      {editContent}
                    </div>
                  ),
                },
              ]}
            />
          </>
        ) : (
          <Empty
            description="请从左侧选择一个 Skill 进行编辑"
            style={{ marginTop: 80 }}
          />
        )}
      </Content>

      {/* ── 新建弹窗 ── */}
      <Modal
        title="新建 Skill"
        open={createModalOpen}
        onCancel={() => { setCreateModalOpen(false); setNewName(''); }}
        onOk={handleCreate}
        confirmLoading={creating}
        okText="创建"
        cancelText="取消"
      >
        <Form layout="vertical">
          <Form.Item label="Skill 名称（英文下划线）" required>
            <Input
              value={newName}
              onChange={e => setNewName(e.target.value)}
              placeholder="例如：disk_full_diagnosis"
              onPressEnter={handleCreate}
            />
          </Form.Item>
        </Form>
      </Modal>
    </Layout>
  );
};

export default Skills;
