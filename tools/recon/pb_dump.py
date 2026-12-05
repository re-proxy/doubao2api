"""Dump protobuf FileDescriptorSet files into readable proto3 text.

Usage:
  python pb_dump.py <desc-file> [--list] [--grep KW] [--out DIR] [--stats]
"""
import sys
import os
import re
import argparse

from google.protobuf import descriptor_pb2

F = descriptor_pb2.FieldDescriptorProto

TYPE_NAMES = {
    F.TYPE_DOUBLE: "double", F.TYPE_FLOAT: "float", F.TYPE_INT64: "int64",
    F.TYPE_UINT64: "uint64", F.TYPE_INT32: "int32", F.TYPE_FIXED64: "fixed64",
    F.TYPE_FIXED32: "fixed32", F.TYPE_BOOL: "bool", F.TYPE_STRING: "string",
    F.TYPE_GROUP: "group", F.TYPE_MESSAGE: "message", F.TYPE_BYTES: "bytes",
    F.TYPE_UINT32: "uint32", F.TYPE_ENUM: "enum", F.TYPE_SFIXED32: "sfixed32",
    F.TYPE_SFIXED64: "sfixed64", F.TYPE_SINT32: "sint32", F.TYPE_SINT64: "sint64",
}


def load(path):
    fds = descriptor_pb2.FileDescriptorSet()
    with open(path, "rb") as fh:
        fds.ParseFromString(fh.read())
    return fds


def field_line(f):
    label = ""
    if f.label == F.LABEL_REPEATED:
        label = "repeated "
    elif f.label == F.LABEL_REQUIRED:
        label = "required "
    if f.type in (F.TYPE_MESSAGE, F.TYPE_ENUM, F.TYPE_GROUP):
        typ = "." + f.type_name.lstrip(".")
    else:
        typ = TYPE_NAMES.get(f.type, str(f.type))
    opts = []
    try:
        if f.options.map_entry:
            opts.append("map_entry")
    except AttributeError:
        pass
    try:
        if f.proto3_optional:
            opts.append("proto3_optional")
    except AttributeError:
        pass
    o = (" [%s]" % ", ".join(opts)) if opts else ""
    return "  %s%s %s = %d%s;" % (label, typ, f.name, f.number, o)


def enum_text(e, ind=""):
    out = ["%senum %s {" % (ind, e.name)]
    for v in e.value:
        out.append("%s  %s = %d;" % (ind, v.name, v.number))
    out.append("%s}" % ind)
    return out


def msg_text(m, ind=""):
    out = []
    opts = []
    o = m.options
    if o.map_entry:
        opts.append("map_entry = true")
    suffix = (" (%s)" % "; ".join(opts)) if opts else ""
    out.append("%smessage %s%s {" % (ind, m.name, suffix))
    body = ind + "  "
    for f in m.field:
        out.append(body + field_line(f).strip())
    for e in m.enum_type:
        out.extend(enum_text(e, body))
    for n in m.nested_type:
        out.extend(msg_text(n, body))
    for oneof in m.oneof_decl:
        out.append(body + "oneof %s { }  // index %d" % (oneof.name, list(m.oneof_decl).index(oneof)))
    out.append("%s}" % ind)
    return out


def file_text(fd):
    out = []
    out.append("// file: %s" % fd.name)
    out.append('syntax = "proto3";')
    if fd.package:
        out.append("package %s;" % fd.package)
    for dep in fd.dependency:
        out.append('import "%s";' % dep)
    for e in fd.enum_type:
        out.extend(enum_text(e))
    for m in fd.message_type:
        out.extend(msg_text(m))
    for s in fd.service:
        out.append("service %s {" % s.name)
        for meth in s.method:
            out.append("  rpc %s (.%s) returns (.%s);" % (
                meth.name, meth.input_type.lstrip("."), meth.output_type.lstrip(".")))
        out.append("}")
    return "\n".join(out)


def collect_symbols(fd):
    """Flatten message/enum names for grep."""
    syms = []

    def walk_msg(m, prefix):
        full = prefix + m.name
        syms.append(full)
        for n in m.nested_type:
            walk_msg(n, full + ".")

    for m in fd.message_type:
        walk_msg(m, fd.package + "." if fd.package else "")
    for e in fd.enum_type:
        syms.append((fd.package + "." if fd.package else "") + e.name)
    for s in fd.service:
        syms.append((fd.package + "." if fd.package else "") + "service:" + s.name)
    return syms


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("desc")
    ap.add_argument("--stats", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--grep", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--file", default=None, help="dump only this file name (substring)")
    args = ap.parse_args()

    fds = load(args.desc)
    print("files: %d" % len(fds.file))

    if args.stats:
        n_msg = sum(1 for fd in fds.file for _ in fd.message_type)
        n_svc = sum(len(fd.service) for fd in fds.file)
        n_meth = sum(len(s.method) for fd in fds.file for s in fd.service)
        print("top-level messages: %d, services: %d, methods: %d" % (n_msg, n_svc, n_meth))
        print("\nfiles with services:")
        for fd in fds.file:
            if fd.service:
                print("  %-70s %d svc  %s" % (fd.name, len(fd.service),
                      ", ".join(s.name for s in fd.service)))
        return

    if args.list:
        for fd in fds.file:
            syms = collect_symbols(fd)
            print("%s  (%d syms)" % (fd.name, len(syms)))
        return

    if args.grep:
        rx = re.compile(args.grep, re.I)
        hits = 0
        for fd in fds.file:
            syms = collect_symbols(fd)
            matched = [s for s in syms if rx.search(s)]
            if matched:
                hits += len(matched)
                print("== %s" % fd.name)
                for s in matched[:60]:
                    print("   %s" % s)
        print("total matched symbols: %d" % hits)
        return

    if args.out or args.file:
        os.makedirs(args.out or ".", exist_ok=True)
        n = 0
        for fd in fds.file:
            if args.file and args.file.lower() not in fd.name.lower():
                continue
            if fd.name.startswith("google/protobuf/"):
                continue
            txt = file_text(fd)
            if args.out:
                fn = os.path.join(args.out, fd.name.replace("/", "__") + ".proto")
                with open(fn, "w", encoding="utf-8") as fh:
                    fh.write(txt + "\n")
                n += 1
            else:
                print(txt)
        if args.out:
            print("wrote %d files to %s" % (n, args.out))


if __name__ == "__main__":
    main()
