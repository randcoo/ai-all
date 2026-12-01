import type {
  Finding,
  FindingStatus,
  LocalizedFinding,
  ReviewLanguage,
  Severity,
} from "./types";

export const languageLabels: Record<ReviewLanguage, string> = {
  en: "English",
  zh: "简体中文",
  ko: "한국어",
};

export const severityDescriptionsByLanguage: Record<
  ReviewLanguage,
  Record<Severity, string>
> = {
  en: {
    P0: "Critical — must fix before merge",
    P1: "High — should fix before merge",
    P2: "Medium — fix soon",
    P3: "Low — optional improvement",
  },
  zh: {
    P0: "严重 — 合并前必须修复",
    P1: "高 — 合并前应该修复",
    P2: "中 — 尽快修复",
    P3: "低 — 可选改进",
  },
  ko: {
    P0: "심각 — 병합 전 수정 필수",
    P1: "높음 — 병합 전 수정 권장",
    P2: "보통 — 빠른 수정 권장",
    P3: "낮음 — 선택적 개선",
  },
};

export const findingStatusLabelsByLanguage: Record<
  ReviewLanguage,
  Record<FindingStatus, string>
> = {
  en: {
    pending: "Pending review",
    approved: "Approved",
    rejected: "Rejected",
    changes_requested: "Changes requested",
    publishing: "Publishing",
    published: "Published",
    failed: "Publish failed",
  },
  zh: {
    pending: "待审核",
    approved: "已批准",
    rejected: "已拒绝",
    changes_requested: "要求修改",
    publishing: "发布中",
    published: "已发布",
    failed: "发布失败",
  },
  ko: {
    pending: "검토 대기",
    approved: "승인됨",
    rejected: "거부됨",
    changes_requested: "변경 요청됨",
    publishing: "게시 중",
    published: "게시됨",
    failed: "게시 실패",
  },
};

export const findingCopy: Record<
  ReviewLanguage,
  {
    problem: string;
    suggestion: string;
    reviewerNote: string;
    edit: string;
    reject: string;
    requestChanges: string;
    approve: string;
    approveAndPublish: string;
    viewComment: string;
    publishLanguage: string;
    requestChangesOnPr: string;
    fallback: string;
    publishedTerminal: string;
    publishingTerminal: string;
    evidence: string;
    sourceLineage: string;
  }
> = {
  en: {
    problem: "Problem",
    suggestion: "Suggested fix",
    reviewerNote: "Reviewer note",
    edit: "Edit",
    reject: "Reject",
    requestChanges: "Request changes",
    approve: "Approve",
    approveAndPublish: "Approve + publish",
    viewComment: "View comment",
    publishLanguage: "Publish language",
    requestChangesOnPr: "Request changes on PR",
    fallback: "English fallback",
    publishedTerminal: "Published inline comment. This Final Finding is read-only.",
    publishingTerminal: "Publication is in progress. This Final Finding is temporarily read-only.",
    evidence: "Evidence",
    sourceLineage: "Source lineage",
  },
  zh: {
    problem: "问题",
    suggestion: "建议",
    reviewerNote: "审核备注",
    edit: "编辑",
    reject: "拒绝",
    requestChanges: "要求修改",
    approve: "批准",
    approveAndPublish: "批准并发布",
    viewComment: "查看评论",
    publishLanguage: "发布语言",
    requestChangesOnPr: "向 PR 请求修改",
    fallback: "暂无翻译，显示英文",
    publishedTerminal: "已发布为 Inline 评论。此 Final Finding 为只读。",
    publishingTerminal: "正在发布评论。此 Final Finding 暂时为只读。",
    evidence: "证据",
    sourceLineage: "来源链路",
  },
  ko: {
    problem: "문제",
    suggestion: "제안",
    reviewerNote: "검토자 메모",
    edit: "편집",
    reject: "거부",
    requestChanges: "변경 요청",
    approve: "승인",
    approveAndPublish: "승인 후 게시",
    viewComment: "댓글 보기",
    publishLanguage: "게시 언어",
    requestChangesOnPr: "PR에 변경 요청",
    fallback: "번역이 없어 영어로 표시",
    publishedTerminal: "인라인 댓글로 게시되었습니다. 이 Final Finding은 읽기 전용입니다.",
    publishingTerminal: "댓글을 게시하는 중입니다. 이 Final Finding은 일시적으로 읽기 전용입니다.",
    evidence: "증거",
    sourceLineage: "출처 lineage",
  },
};

export function localizedFinding(
  finding: Finding,
  language: ReviewLanguage,
): { content: LocalizedFinding; fallback: boolean } {
  if (language === "en") {
    return {
      content: {
        title: finding.title,
        body: finding.body,
        suggestion: finding.suggestion,
      },
      fallback: false,
    };
  }
  const translated = finding.translations?.[language];
  return translated
    ? { content: translated, fallback: false }
    : {
        content: {
          title: finding.title,
          body: finding.body,
          suggestion: finding.suggestion,
        },
        fallback: true,
      };
}
