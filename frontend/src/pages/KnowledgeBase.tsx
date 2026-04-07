import React, { useState } from 'react';
import {
  Card,
  List,
  Input,
  Select,
  Space,
  Button,
  Modal,
  Form,
  Tag,
  message,
  Typography,
  Divider,
} from 'antd';
import {
  SearchOutlined,
  PlusOutlined,
  BookOutlined,
  EyeOutlined,
  EditOutlined,
  DeleteOutlined,
} from '@ant-design/icons';
import type { KnowledgeArticle } from '@/types';
import apiService from '@/services/api';

const { Title, Paragraph } = Typography;
const { TextArea } = Input;

const KnowledgeBase: React.FC = () => {
  const [articles, setArticles] = useState<KnowledgeArticle[]>([]);
  const [loading, setLoading] = useState(false);
  const [searchText, setSearchText] = useState('');
  const [categoryFilter, setCategoryFilter] = useState<string>('all');
  const [selectedArticle, setSelectedArticle] = useState<KnowledgeArticle | null>(null);
  const [detailVisible, setDetailVisible] = useState(false);
  const [modalVisible, setModalVisible] = useState(false);
  const [editingArticle, setEditingArticle] = useState<KnowledgeArticle | null>(null);
  const [form] = Form.useForm();
  const [submitting, setSubmitting] = useState(false);

  const fetchArticles = async () => {
    try {
      setLoading(true);
      const response = await apiService.getKnowledgeArticles({ pageSize: 100 });
      setArticles(response.items);
    } catch (error) {
      message.error('加载知识库失败');
    } finally {
      setLoading(false);
    }
  };

  React.useEffect(() => {
    fetchArticles();
  }, []);

  const handleSearch = async () => {
    if (!searchText.trim()) {
      fetchArticles();
      return;
    }

    try {
      setLoading(true);
      const results = await apiService.searchKnowledge(searchText);
      setArticles(results);
    } catch (error) {
      message.error('搜索失败');
    } finally {
      setLoading(false);
    }
  };

  const handleAdd = () => {
    setEditingArticle(null);
    form.resetFields();
    setModalVisible(true);
  };

  const handleEdit = (article: KnowledgeArticle) => {
    setEditingArticle(article);
    form.setFieldsValue(article);
    setModalVisible(true);
  };

  const handleDelete = async (id: string) => {
    try {
      await apiService.deleteKnowledgeArticle(id);
      message.success('文章删除成功');
      fetchArticles();
    } catch (error) {
      message.error('删除失败');
    }
  };

  const handleSubmit = async () => {
    try {
      const values = await form.validateFields();
      setSubmitting(true);

      if (editingArticle) {
        await apiService.updateKnowledgeArticle(editingArticle.id, values);
        message.success('文章更新成功');
      } else {
        await apiService.createKnowledgeArticle(values);
        message.success('文章创建成功');
      }

      setModalVisible(false);
      form.resetFields();
      fetchArticles();
    } catch (error) {
      console.error('Submit error:', error);
    } finally {
      setSubmitting(false);
    }
  };

  const showDetails = (article: KnowledgeArticle) => {
    setSelectedArticle(article);
    setDetailVisible(true);
  };

  const filteredArticles = articles.filter(article => {
    const q = searchText.toLowerCase();
    const tags = Array.isArray(article.tags) ? article.tags : [];
    const matchSearch = !q ||
      (article.title || '').toLowerCase().includes(q) ||
      (article.content || '').toLowerCase().includes(q) ||
      tags.some(tag => (tag || '').toLowerCase().includes(q));
    const matchCategory = categoryFilter === 'all' || article.category === categoryFilter;
    return matchSearch && matchCategory;
  });

  // 获取所有分类
  const categories = Array.from(new Set(articles.map(a => a.category)));

  return (
    <div>
      <Card
        title="知识库"
        extra={
          <Space>
            <Input
              placeholder="搜索文章..."
              prefix={<SearchOutlined />}
              style={{ width: 250 }}
              value={searchText}
              onChange={(e) => setSearchText(e.target.value)}
              onPressEnter={handleSearch}
              allowClear
              onClear={fetchArticles}
            />
            <Select
              style={{ width: 150 }}
              value={categoryFilter}
              onChange={setCategoryFilter}
              options={[
                { value: 'all', label: '全部分类' },
                ...categories.map(cat => ({ value: cat, label: cat })),
              ]}
            />
            <Button type="primary" icon={<PlusOutlined />} onClick={handleAdd}>
              新建文章
            </Button>
          </Space>
        }
      >
        <List
          loading={loading}
          itemLayout="vertical"
          dataSource={filteredArticles}
          pagination={{
            pageSize: 10,
            showSizeChanger: true,
          }}
          renderItem={(article) => (
            <List.Item
              key={article.id}
              actions={[
                <Button
                  key="view"
                  type="link"
                  icon={<EyeOutlined />}
                  onClick={() => showDetails(article)}
                >
                  查看
                </Button>,
                <Button
                  key="edit"
                  type="link"
                  icon={<EditOutlined />}
                  onClick={() => handleEdit(article)}
                >
                  编辑
                </Button>,
                <Button
                  key="delete"
                  type="link"
                  danger
                  icon={<DeleteOutlined />}
                  onClick={() => handleDelete(article.id)}
                >
                  删除
                </Button>,
              ]}
              extra={
                <div style={{ width: 200 }}>
                  <Tag color="blue">{article.category}</Tag>
                  <div style={{ marginTop: 8, fontSize: 12, color: '#999' }}>
                    浏览：{article.views} | {new Date(article.updatedAt).toLocaleDateString('zh-CN')}
                  </div>
                </div>
              }
            >
              <List.Item.Meta
                title={
                  <Space>
                    <BookOutlined style={{ color: '#1890ff' }} />
                    <Title level={5} style={{ margin: 0 }}>{article.title}</Title>
                  </Space>
                }
                description={
                  <Space wrap>
                    {(article.tags || []).map(tag => (
                      <Tag key={tag} color="green">{tag}</Tag>
                    ))}
                  </Space>
                }
              />
              <Paragraph
                ellipsis={{ rows: 2 }}
                style={{ marginTop: 12, color: '#666' }}
              >
                {article.content}
              </Paragraph>
            </List.Item>
          )}
        />
      </Card>

      {/* 文章详情弹窗 */}
      <Modal
        title={
          <Space>
            <BookOutlined style={{ color: '#1890ff' }} />
            {selectedArticle?.title}
          </Space>
        }
        open={detailVisible}
        onCancel={() => setDetailVisible(false)}
        footer={[
          <Button key="close" onClick={() => setDetailVisible(false)}>
            关闭
          </Button>,
        ]}
        width={800}
      >
        {selectedArticle && (
          <>
            <Space style={{ marginBottom: 16 }} wrap>
              <Tag color="blue">{selectedArticle.category}</Tag>
              {(selectedArticle.tags || []).map(tag => (
                <Tag key={tag} color="green">{tag}</Tag>
              ))}
            </Space>
            <Divider />
            <div style={{ lineHeight: 1.8 }}>
              <Paragraph>{selectedArticle.content}</Paragraph>
            </div>
            <Divider />
            <div style={{ fontSize: 12, color: '#999' }}>
              作者：{selectedArticle.author} | 
              创建：{new Date(selectedArticle.createdAt).toLocaleString('zh-CN')} | 
              更新：{new Date(selectedArticle.updatedAt).toLocaleString('zh-CN')}
            </div>
          </>
        )}
      </Modal>

      {/* 创建/编辑文章弹窗 */}
      <Modal
        title={editingArticle ? '编辑文章' : '新建文章'}
        open={modalVisible}
        onOk={handleSubmit}
        onCancel={() => setModalVisible(false)}
        confirmLoading={submitting}
        width={800}
      >
        <Form
          form={form}
          layout="vertical"
          initialValues={{
            category: '故障处理',
            tags: [],
          }}
        >
          <Form.Item
            name="title"
            label="标题"
            rules={[{ required: true, message: '请输入文章标题' }]}
          >
            <Input placeholder="请输入文章标题" />
          </Form.Item>

          <Form.Item
            name="category"
            label="分类"
            rules={[{ required: true, message: '请选择文章分类' }]}
          >
            <Select
              placeholder="选择分类"
              options={[
                { value: '故障处理', label: '故障处理' },
                { value: '性能优化', label: '性能优化' },
                { value: '最佳实践', label: '最佳实践' },
                { value: '操作手册', label: '操作手册' },
                { value: '常见问题', label: '常见问题' },
              ]}
            />
          </Form.Item>

          <Form.Item
            name="tags"
            label="标签"
            rules={[{ required: true, message: '请输入标签' }]}
          >
            <Select
              mode="tags"
              placeholder="输入标签后按回车"
              tokenSeparators={[',']}
            />
          </Form.Item>

          <Form.Item
            name="content"
            label="内容"
            rules={[{ required: true, message: '请输入文章内容' }]}
          >
            <TextArea rows={10} placeholder="请输入文章内容（支持 Markdown 语法）" />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
};

export default KnowledgeBase;