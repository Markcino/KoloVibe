/// Route numbers for the comment screens, from the approved Phase 2 Figma baseline (DEC-P2-16;
/// docs/design/PHASE-02_Figma_Frame_Register.csv, M-400 to M-408) and FP-CM section 10.
///
/// M-402 (posting and retry), M-403 (edit) and M-405 (comments off or empty) are states of the comment sheet, so
/// their numbers open the sheet of the video named by the route. M-401 and M-404 name a comment; M-400, M-406 and
/// M-407 name a video; M-408 names nothing.
class CommentScreens {
  const CommentScreens._();
  static const first = 400;
  static const last = 408;

  static const sheet = 400;
  static const replies = 401;
  static const posting = 402;
  static const edit = 403;
  static const report = 404;
  static const empty = 405;
  static const settings = 406;
  static const held = 407;
  static const blocked = 408;

  static bool contains(int screen) => screen >= first && screen <= last;
}

/// The closed-by-default comments flag for the app.
///
/// The Gateway's `comments` capability is closed by default on the server, and the app keeps its comment screens
/// closed as well: they open only when a build sets `--dart-define=KOLOVIBE_COMMENTS_ENABLED=true`. With the flag
/// closed no comment request is ever sent, the video, manage-video and privacy screens show no comment entry, and a
/// comment route shows only an unavailable notice.
class CommentsFeature {
  const CommentsFeature._();
  static const enabled = bool.fromEnvironment('KOLOVIBE_COMMENTS_ENABLED');
}
