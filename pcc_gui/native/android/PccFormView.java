package org.allstoalls.pcc.gui;

import android.content.Context;
import android.graphics.Typeface;
import android.os.Looper;
import android.text.Editable;
import android.text.TextWatcher;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import java.util.HashMap;
import java.util.Map;

/** UI-thread adapter for short, synchronous form events. The owner closes it at teardown. */
public final class PccFormView extends LinearLayout {
    public interface Engine {
        byte[] dispatch(long surface, long revision, long node, int kind, String text);
        void release(long surface);
    }

    private final FormTree tree;
    private final Engine engine;
    private final Map<Long, View> views = new HashMap<>();
    private boolean applying, closed;

    public PccFormView(Context context, long surface, Engine engine) {
        super(context);
        requireMainThread();
        if (engine == null) throw new IllegalArgumentException("Missing form engine");
        this.engine = engine;
        tree = new FormTree(surface);
        setOrientation(VERTICAL);
        int inset = (int) (getResources().getDisplayMetrics().density * 18);
        setPadding(inset, inset, inset, inset);
        send(-1, 0, "");
    }

    private static void requireMainThread() {
        if (Looper.myLooper() != Looper.getMainLooper()) throw new IllegalStateException("Expected the UI thread");
    }

    private void send(long id, int kind, String value) {
        requireMainThread();
        if (closed || applying || (kind != 0 && !views.containsKey(id))) return;
        applying = true;
        try {
            tree.apply(engine.dispatch(tree.handle, tree.revision(), id, kind, value));
            reconcile();
        } catch (RuntimeException failure) {
            close();
            throw failure;
        } finally {
            applying = false;
        }
    }

    private View make(final FormTree.Row row) {
        if (row.role == 3) {
            final EditText input = new EditText(getContext());
            input.setSingleLine(true);
            input.setHint("Text input");
            input.addTextChangedListener(new TextWatcher() {
                public void beforeTextChanged(CharSequence text, int start, int count, int after) {}
                public void onTextChanged(CharSequence text, int start, int before, int count) {}
                public void afterTextChanged(Editable text) {
                    if (views.get(row.id) == input) send(row.id, 2, text.toString());
                }
            });
            return input;
        }
        if (row.role == 4 || row.role == 5) {
            Button button = new Button(getContext());
            button.setOnClickListener(new OnClickListener() {
                public void onClick(View sender) {
                    if (views.get(row.id) == sender) send(row.id, 1, "");
                }
            });
            if (row.role == 4) button.setTypeface(Typeface.DEFAULT_BOLD);
            return button;
        }
        if (row.role == 6) {
            ProgressBar progress = new ProgressBar(getContext(), null, android.R.attr.progressBarStyleHorizontal);
            progress.setMax(100);
            return progress;
        }
        TextView text = new TextView(getContext());
        text.setTextSize(row.role == 1 ? 28 : (row.role == 7 ? 12 : 16));
        if (row.role == 1) text.setTypeface(Typeface.DEFAULT_BOLD);
        return text;
    }

    private void reconcile() {
        int position = 0;
        Map<Long, View> kept = new HashMap<>();
        for (FormTree.Row row : tree.controls()) {
            View view = views.get(row.id);
            if (view == null || ((FormTree.Row) view.getTag()).role != row.role) view = make(row);
            if (view.getTag() != row) {
                if (row.role == 6) {
                    ((ProgressBar) view).setProgress((int) Double.parseDouble(row.text));
                    view.setContentDescription(row.text + "%");
                } else if (!row.text.contentEquals(((TextView) view).getText())) {
                    // An echoed edit must preserve the IME's marked text and caret.
                    ((TextView) view).setText(row.text);
                }
                view.setTag(row);
            }
            if (indexOfChild(view) != position) {
                if (view.getParent() == this) removeView(view);
                addView(view, position, new LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT));
            }
            kept.put(row.id, view);
            position++;
        }
        while (getChildCount() > position) removeViewAt(position);
        views.clear();
        views.putAll(kept);
    }

    public void close() {
        requireMainThread();
        if (closed) return;
        closed = true;
        views.clear();
        removeAllViews();
        engine.release(tree.handle);
    }
}
