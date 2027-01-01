from flask import Flask, render_template, request

import compiler_core as cc

app = Flask(__name__)
MAX_LENGTH = 500  # keeps one line of input to a sensible size


@app.route("/", methods=["GET", "POST"])
def index():
    context = {"source": "", "optimize": False}
    if request.method == "POST":
        source = request.form.get("source", "").strip()
        context["source"] = source
        context["optimize"] = "optimize" in request.form
        if not source:
            context["input_error"] = "Type a line of code first."
        elif len(source) > MAX_LENGTH:
            context["input_error"] = f"Keep the input under {MAX_LENGTH} characters."
        else:
            compile_source(source, context)
    return render_template("index.html", **context)


def compile_source(source, context):
    tokens, lex_error = cc.tokenize(source)
    context.update(compiled=True, tokens=tokens, lex_error=lex_error)
    if lex_error:
        return  # later phases stay hidden
    context["symbols"] = cc.build_symbol_table(tokens)
    context["ok"], context["message"] = cc.parse(tokens)
    context["first_follow"] = cc.first_follow()
    context["terminals"] = cc.TERMINALS
    context["grid"] = cc.ll1_grid()
    if not context["ok"]:
        return  # no traces, TAC or target code after a syntax error

    statements = cc.split_statements(tokens)
    context["ll1_traces"] = [cc.ll1_trace(s) for s in statements]
    context["sr_traces"] = [cc.shift_reduce_trace(cc.expression_of(s))
                            for s in statements]
    tac = cc.generate_tac(tokens)
    context["tac"] = cc.format_tac(tac)
    if context["optimize"]:
        tac = cc.optimize_tac(tac)
        context["optimized"] = cc.format_tac(tac)
    context["target"] = cc.generate_target(tac)


@app.errorhandler(Exception)
def handle_error(error):
    app.logger.exception(error)
    code = getattr(error, "code", 500)
    return render_template("index.html", source="",
                           input_error="That request could not be processed. Try another input."), code


if __name__ == "__main__":
    app.run(debug=False)
