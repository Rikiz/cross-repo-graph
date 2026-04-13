# Cross Repo Graph - 跨仓库API调用链分析系统

## 系统架构

```
┌─────────────────────────────────────────────────────────────────┐
│                         CLI Layer                                │
│                    (click + rich display)                        │
└────────────────────────┬────────────────────────────────────────┘
                         │
┌────────────────────────▼────────────────────────────────────────┐
│                      API Layer                                   │
│              TraceService / QueryService                         │
└────────────────────────┬────────────────────────────────────────┘
                         │
┌────────────────────────▼────────────────────────────────────────┐
│                   Graph Layer                                    │
│           Neo4j Client / GraphRepository                         │
└────────────────────────┬────────────────────────────────────────┘
                         │
         ┌───────────────┼───────────────┐
         ▼               ▼               ▼
┌─────────────┐  ┌──────────────┐  ┌──────────────┐
│   Semantic  │  │   Matcher    │  │    Parser    │
│   Engine    │  │   Service    │  │   Service    │
└──────┬──────┘  └──────┬───────┘  └──────┬───────┘
       │                │                 │
       └────────────────┼─────────────────┘
                        ▼
              ┌──────────────────┐
              │   Data Models    │
              │  (IR / Graph)    │
              └──────────────────┘
```

## 模块说明

### 1. Parsers（解析器层）
- **JavaParser**: 基于 tree-sitter 解析 Java AST
- **PythonParser**: 基于 AST 模块解析 Python
- **TypeScriptParser**: 基于 tree-sitter 解析 TS/TSX
- **ConfigParser**: 解析 JSON/YAML/XML 配置文件

### 2. Semantic Engine（语义引擎层）
- **CallDetector**: 检测 HTTP 调用（requests/axios/Feign等）
- **DefineDetector**: 检测 API 定义（@RequestMapping等）
- **ConfigClassifier**: 配置语义分类（API key识别）
- **ConfidenceScorer**: 置信度计算

### 3. Matcher（匹配层）
- **PathNormalizer**: API 路径标准化
- **FuzzyMatcher**: 模糊匹配算法
- **ServiceMapper**: 服务名映射
- **CrossRepoMatcher**: 跨仓库匹配（score > 0.75）

### 4. Graph Layer（图数据层）
- **Neo4jClient**: Neo4j 连接管理
- **GraphBuilder**: 构建节点和边
- **GraphRepository**: 图查询接口

### 5. API & CLI（应用层）
- **TraceService**: 追踪 API 调用链
- **QueryService**: 图谱查询
- **CLI**: 命令行交互界面

## 数据流

```
Repo1, Repo2, Repo3
        │
        ▼
    ┌─────────┐
    │ Parsers │ ──→ AST/Config IR
    └────┬────┘
         ▼
    ┌──────────┐
    │ Semantic │ ──→ Calls/Defines/Configs
    │  Engine  │
    └────┬─────┘
         ▼
    ┌──────────┐
    │ Matcher  │ ──→ Cross-Repo Matches
    └────┬─────┘
         ▼
    ┌──────────┐
    │  Graph   │ ──→ Neo4j Graph
    │ Builder  │
    └────┬─────┘
         ▼
    ┌──────────┐
    │   CLI    │ ──→ Trace Query Results
    └──────────┘
```

## 快速开始

```bash
# 安装依赖
pip install -r requirements.txt

# 初始化数据库
python -m src.cli.main init --uri bolt://localhost:7687

# 分析仓库
python -m src.cli.main analyze --repos /path/to/repo1 /path/to/repo2 /path/to/repo3

# 查询调用链
python -m src.cli.main trace --api /v1/user

# 查询图谱
python -m src.cli.main query --service user-service
```

## 配置

配置文件位于 `config/settings.yaml`
